from __future__ import annotations

import hashlib
import json
import platform
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy
import pandas
import scipy

from medstats_local.database import Database
from medstats_local.engines.rules import PROJECT_FIELD_BY_GUIDED_KEY


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


JSON_FIELDS = {
    "structured_design_json": {},
    "plan_draft_json": {},
    "required_variables_json": [],
    "unresolved_json": [],
    "statistician_questions_json": [],
}


PROJECT_EDITABLE_FIELDS = {
    "name",
    "idea",
    "purpose",
    "hypothesis",
    "design",
    "primary_outcome",
    "secondary_outcomes",
    "stage",
    "analysis_status",
    *(field.removesuffix("_json") for field in JSON_FIELDS),
}


class ProjectService:
    def __init__(self, database: Database):
        self.database = database

    def create_project(self, name: str, idea: str = "", design: str = "") -> dict[str, Any]:
        if not name.strip():
            raise ValueError("研究名を入力してください。")
        project_id = str(uuid.uuid4())
        stamp = datetime.now().strftime("%Y%m%d")
        study_id = f"ST-{stamp}-{project_id[:6].upper()}"
        timestamp = now_iso()
        initial_design = {"design": design.strip()} if design.strip() else {}
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO projects(
                    id, study_id, name, idea, design, structured_design_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id, study_id, name.strip(), idea.strip(), design.strip(),
                    json_dumps(initial_design), timestamp, timestamp,
                ),
            )
            connection.execute(
                "INSERT INTO update_history(project_id, action, details, created_at) VALUES (?, ?, ?, ?)",
                (project_id, "プロジェクト作成", "研究プロジェクトを作成", timestamp),
            )
        return self.get_project(project_id)

    def _row_to_project(self, row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        for field, default in JSON_FIELDS.items():
            result[field.removesuffix("_json")] = json_loads(result.pop(field), default)
        return result

    def list_projects(self) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
        return [self._row_to_project(row) for row in rows]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.database.read() as connection:
            row = connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise KeyError("研究プロジェクトが見つかりません。")
        return self._row_to_project(row)

    def update_project(self, project_id: str, **changes: Any) -> dict[str, Any]:
        invalid = set(changes) - PROJECT_EDITABLE_FIELDS
        if invalid:
            raise ValueError(f"変更できない項目です: {', '.join(sorted(invalid))}")
        if "name" in changes and not str(changes["name"]).strip():
            raise ValueError("研究名を空欄にはできません。")
        columns: list[str] = []
        values: list[Any] = []
        for key, value in changes.items():
            db_key = f"{key}_json" if f"{key}_json" in JSON_FIELDS else key
            columns.append(f"{db_key} = ?")
            values.append(json_dumps(value) if db_key in JSON_FIELDS else value)
        if not columns:
            return self.get_project(project_id)
        timestamp = now_iso()
        columns.append("updated_at = ?")
        values.extend((timestamp, project_id))
        with self.database.transaction() as connection:
            cursor = connection.execute(
                f"UPDATE projects SET {', '.join(columns)} WHERE id = ?",  # columns are whitelisted
                values,
            )
            if cursor.rowcount != 1:
                raise KeyError("研究プロジェクトが見つかりません。")
            connection.execute(
                "INSERT INTO update_history(project_id, action, details, created_at) VALUES (?, ?, ?, ?)",
                (project_id, "プロジェクト更新", ", ".join(changes), timestamp),
            )
        return self.get_project(project_id)

    def add_brainstorm_entry(
        self, project_id: str, role: str, content: str, question_key: str | None = None
    ) -> int:
        if role not in {"user", "assistant", "system"}:
            raise ValueError("不正な発言者区分です。")
        if not content.strip():
            raise ValueError("内容を入力してください。")
        timestamp = now_iso()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO brainstorm_entries(project_id, role, question_key, content, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (project_id, role, question_key, content.strip(), timestamp),
            )
            connection.execute(
                "UPDATE projects SET stage = ?, updated_at = ? WHERE id = ?",
                ("壁打ち中", timestamp, project_id),
            )
        return int(cursor.lastrowid)

    def list_brainstorm_entries(self, project_id: str) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM brainstorm_entries WHERE project_id = ? ORDER BY id", (project_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def answer_guided_question(
        self,
        project_id: str,
        question_key: str,
        answer: str,
        sync_project_field: bool = True,
    ) -> dict[str, Any]:
        project = self.get_project(project_id)
        design = dict(project["structured_design"])
        design[question_key] = answer.strip() or "分からない"
        self.add_brainstorm_entry(project_id, "user", design[question_key], question_key)
        changes: dict[str, Any] = {"structured_design": design}
        project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(question_key)
        if project_field and sync_project_field:
            changes[project_field] = design[question_key]
        return self.update_project(project_id, **changes)

    def revise_guided_answer(
        self,
        project_id: str,
        question_key: str,
        answer: str,
        label: str,
        reason: str = "",
        sync_project_field: bool = True,
    ) -> dict[str, Any]:
        new_value = answer.strip()
        if not new_value:
            raise ValueError("変更後の内容を入力してください。")
        project = self.get_project(project_id)
        design = dict(project["structured_design"])
        if question_key not in design:
            raise ValueError("まだ回答していない項目は見直しできません。")
        old_value = str(design[question_key])
        if old_value == new_value:
            return project
        design[question_key] = new_value
        changes: dict[str, Any] = {"structured_design": design}
        project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(question_key)
        if project_field and sync_project_field:
            changes[project_field] = new_value
        updated = self.update_project(project_id, **changes)
        detail = f"【{label}を修正】\n変更前：{old_value}\n変更後：{new_value}"
        if reason.strip():
            detail += f"\n変更理由：{reason.strip()}"
        self.add_brainstorm_entry(project_id, "user", detail, f"revision:{question_key}")
        return updated

    def reflect_guided_candidate(self, project_id: str, question_key: str) -> dict[str, Any]:
        project_field = PROJECT_FIELD_BY_GUIDED_KEY.get(question_key)
        if not project_field:
            raise ValueError("この壁打ち項目には研究設計上の反映先がありません。")
        project = self.get_project(project_id)
        candidate = str(project["structured_design"].get(question_key, "")).strip()
        if not candidate or candidate == "分からない":
            raise ValueError("研究設計へ反映できる候補がありません。")
        return self.update_project(project_id, **{project_field: candidate})

    def save_plan_draft(
        self, project_id: str, plan: dict[str, Any], required_variables: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return self.update_project(
            project_id,
            plan_draft=plan,
            required_variables=required_variables,
            stage="解析方法検討中",
        )

    def list_plan_versions(self, project_id: str) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM analysis_plan_versions WHERE project_id = ? ORDER BY id", (project_id,)
            ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["plan"] = json_loads(item.pop("plan_json"), {})
            results.append(item)
        return results

    def latest_plan(self, project_id: str) -> dict[str, Any] | None:
        plans = self.list_plan_versions(project_id)
        return plans[-1] if plans else None

    def finalize_plan(
        self,
        project_id: str,
        plan: dict[str, Any],
        change_summary: str,
        change_type: str = "minor",
    ) -> dict[str, Any]:
        if not plan.get("primary_analysis", "").strip():
            raise ValueError("主解析を入力してから解析計画を確定してください。")
        latest = self.latest_plan(project_id)
        if latest is None:
            version = "1.0"
            change_type = "initial"
            if not change_summary.strip():
                change_summary = "初回確定"
        else:
            major, minor = (int(part) for part in latest["version"].split("."))
            if change_type == "major":
                version = f"{major + 1}.0"
            elif change_type == "minor":
                version = f"{major}.{minor + 1}"
            else:
                raise ValueError("変更区分はmajorまたはminorを指定してください。")
            if not change_summary.strip():
                raise ValueError("確定済み計画からの変更理由を入力してください。")
        timestamp = now_iso()
        plan_json = json_dumps(plan)
        checksum = hashlib.sha256(plan_json.encode("utf-8")).hexdigest()
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO analysis_plan_versions(
                    project_id, version, change_type, change_summary, plan_json,
                    checksum_sha256, finalized_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    version,
                    change_type,
                    change_summary.strip(),
                    plan_json,
                    checksum,
                    timestamp,
                ),
            )
            connection.execute(
                """UPDATE projects SET plan_status = ?, stage = ?, plan_draft_json = ?,
                   updated_at = ? WHERE id = ?""",
                (f"Version {version} 確定", "解析計画確定", plan_json, timestamp, project_id),
            )
            connection.execute(
                "INSERT INTO update_history(project_id, action, details, created_at) VALUES (?, ?, ?, ?)",
                (project_id, "解析計画確定", f"Version {version}: {change_summary}", timestamp),
            )
        return self.latest_plan(project_id) or {}

    def save_sample_size(
        self,
        project_id: str,
        method: str,
        inputs: dict[str, Any],
        result: dict[str, Any],
        code: str,
    ) -> str:
        run_id = str(uuid.uuid4())
        timestamp = now_iso()
        with self.database.transaction() as connection:
            connection.execute(
                """INSERT INTO sample_size_runs
                   (id, project_id, method, inputs_json, result_json, code, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (run_id, project_id, method, json_dumps(inputs), json_dumps(result), code, timestamp),
            )
            connection.execute(
                "UPDATE projects SET stage = ?, updated_at = ? WHERE id = ?",
                ("症例数設計中", timestamp, project_id),
            )
        return run_id

    def register_data_file(
        self, project_id: str, path: Path, columns: Iterable[str], row_count: int
    ) -> dict[str, Any]:
        path = path.expanduser().resolve()
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        file_id = str(uuid.uuid4())
        timestamp = now_iso()
        suffix = path.suffix.lower().removeprefix(".")
        with self.database.transaction() as connection:
            connection.execute(
                """INSERT INTO data_files(
                    id, project_id, original_path, file_name, file_type, sha256,
                    size_bytes, columns_json, row_count, registered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    file_id,
                    project_id,
                    str(path),
                    path.name,
                    suffix,
                    digest.hexdigest(),
                    path.stat().st_size,
                    json_dumps(list(columns)),
                    int(row_count),
                    timestamp,
                ),
            )
            connection.execute(
                "UPDATE projects SET stage = ?, updated_at = ? WHERE id = ?",
                ("解析準備中", timestamp, project_id),
            )
        return self.get_data_file(file_id)

    def get_data_file(self, file_id: str) -> dict[str, Any]:
        with self.database.read() as connection:
            row = connection.execute("SELECT * FROM data_files WHERE id = ?", (file_id,)).fetchone()
        if row is None:
            raise KeyError("登録データが見つかりません。")
        result = dict(row)
        result["columns"] = json_loads(result.pop("columns_json"), [])
        return result

    def save_mapping(self, project_id: str, data_file_id: str, mapping: dict[str, str]) -> int:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO column_mappings(project_id, data_file_id, mapping_json, created_at)
                   VALUES (?, ?, ?, ?)""",
                (project_id, data_file_id, json_dumps(mapping), now_iso()),
            )
        return int(cursor.lastrowid)

    def latest_compatible_mapping(self, project_id: str, columns: Iterable[str]) -> dict[str, str]:
        """同じ研究で使用した、現在の列構成にも適用できる最新の対応表を返す。"""
        available = {str(column) for column in columns}
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT mapping_json FROM column_mappings WHERE project_id = ? ORDER BY id DESC",
                (project_id,),
            ).fetchall()
        for row in rows:
            mapping = json_loads(row["mapping_json"], {})
            if mapping and all(str(actual) in available for actual in mapping.values()):
                return {str(logical): str(actual) for logical, actual in mapping.items()}
        return {}

    def save_validation(
        self, project_id: str, data_file_id: str, result: dict[str, Any]
    ) -> str:
        validation_id = str(uuid.uuid4())
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO validation_runs(id, project_id, data_file_id, result_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (validation_id, project_id, data_file_id, json_dumps(result), now_iso()),
            )
        return validation_id

    def save_analysis_run(
        self,
        project_id: str,
        data_file: dict[str, Any],
        method: str,
        classification: str,
        variables: dict[str, Any],
        result: dict[str, Any],
        code: str,
        graph_paths: list[str] | None = None,
        error_text: str | None = None,
        r_code: str = "",
    ) -> str:
        run_id = str(uuid.uuid4())
        latest = self.latest_plan(project_id)
        runtime = {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "numpy": numpy.__version__,
            "pandas": pandas.__version__,
            "scipy": scipy.__version__,
        }
        timestamp = now_iso()
        with self.database.transaction() as connection:
            connection.execute(
                """INSERT INTO analysis_runs(
                    id, project_id, plan_version, classification, method, input_file_id,
                    input_hash, variables_json, exclusions_json, missing_handling,
                    result_json, warnings_json, error_text, code, r_code, runtime_json,
                    graph_paths_json, executed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    project_id,
                    latest["version"] if latest else None,
                    classification,
                    method,
                    data_file["id"],
                    data_file["sha256"],
                    json_dumps(variables),
                    json_dumps(result.get("exclusions", [])),
                    result.get("missing_handling", "解析ごとの完全ケース解析"),
                    json_dumps(result),
                    json_dumps(result.get("warnings", [])),
                    error_text,
                    code,
                    r_code,
                    json_dumps(runtime),
                    json_dumps(graph_paths or []),
                    timestamp,
                ),
            )
            connection.execute(
                "UPDATE projects SET analysis_status = ?, stage = ?, updated_at = ? WHERE id = ?",
                ("実施済み", "解析完了", timestamp, project_id),
            )
        return run_id

    def list_analysis_runs(self, project_id: str) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                """SELECT analysis_runs.*, data_files.original_path AS input_path
                   FROM analysis_runs
                   LEFT JOIN data_files ON data_files.id = analysis_runs.input_file_id
                   WHERE analysis_runs.project_id = ?
                   ORDER BY analysis_runs.executed_at DESC""",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_analysis_artifacts(self, run_id: str, artifact_paths: Iterable[str]) -> None:
        paths = [str(path) for path in artifact_paths]
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE analysis_runs SET graph_paths_json = ? WHERE id = ?",
                (json_dumps(paths), run_id),
            )
            if cursor.rowcount != 1:
                raise KeyError("解析Runが見つからず、出力ファイルを登録できませんでした。")

    def update_analysis_r_code(self, run_id: str, r_code: str) -> None:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE analysis_runs SET r_code = ? WHERE id = ?",
                (r_code, run_id),
            )
            if cursor.rowcount != 1:
                raise KeyError("解析Runが見つからず、Rコードを保存できませんでした。")

    def project_history(self, project_id: str) -> list[dict[str, Any]]:
        with self.database.read() as connection:
            rows = connection.execute(
                "SELECT * FROM update_history WHERE project_id = ? ORDER BY id DESC", (project_id,)
            ).fetchall()
        return [dict(row) for row in rows]
