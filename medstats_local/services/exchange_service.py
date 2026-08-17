from __future__ import annotations

import json
import shutil
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from medstats_local.config import AppPaths, is_icloud_path
from medstats_local.database import Database
from medstats_local.services.project_service import ProjectService, json_dumps, now_iso


EXPORT_TABLES = (
    "brainstorm_entries",
    "analysis_plan_versions",
    "sample_size_runs",
    "data_files",
    "column_mappings",
    "validation_runs",
    "analysis_runs",
    "update_history",
)


class ProjectExchangeService:
    """OSに依存しないJSON/ZIP形式。元の患者データ本体は含めない。"""

    def __init__(self, database: Database, projects: ProjectService, paths: AppPaths):
        self.database = database
        self.projects = projects
        self.paths = paths

    def export_project(self, project_id: str, destination: Path) -> Path:
        destination = destination.expanduser().resolve()
        if is_icloud_path(destination):
            raise ValueError(
                "暗号化されていないプロジェクト形式はiCloudへ保存できません。"
                "iCloudへ保存する場合は暗号化バックアップを使用してください。"
            )
        if destination.suffix.lower() != ".msproj":
            destination = destination.with_suffix(".msproj")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self.database.read() as connection:
            project_row = connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if project_row is None:
                raise KeyError("研究プロジェクトが見つかりません。")
            payload: dict[str, Any] = {
                "format": "medstudy-project",
                "format_version": 1,
                "exported_at": now_iso(),
                "contains_source_data": False,
                "project": dict(project_row),
                "tables": {},
            }
            for table in EXPORT_TABLES:
                rows = connection.execute(
                    f"SELECT * FROM {table} WHERE project_id = ?", (project_id,)
                ).fetchall()
                payload["tables"][table] = [dict(row) for row in rows]
        temporary = destination.with_suffix(destination.suffix + ".partial")
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as package:
            package.writestr("project.json", json.dumps(payload, ensure_ascii=False, indent=2))
            analysis_rows = payload["tables"].get("analysis_runs", [])
            artifact_paths: set[Path] = set()
            for row in analysis_rows:
                try:
                    artifact_paths.update(Path(item) for item in json.loads(row.get("graph_paths_json", "[]")))
                except (TypeError, json.JSONDecodeError):
                    continue
            for path in artifact_paths:
                if path.is_file() and path.resolve().is_relative_to(self.paths.results.resolve()):
                    package.write(path, Path("artifacts") / path.name)
        temporary.replace(destination)
        return destination

    def import_project(self, source: Path) -> dict[str, Any]:
        source = source.expanduser().resolve()
        with zipfile.ZipFile(source) as package:
            if "project.json" not in package.namelist():
                raise ValueError("project.jsonがないため、プロジェクト形式として読み込めません。")
            payload = json.loads(package.read("project.json").decode("utf-8"))
            if payload.get("format") != "medstudy-project" or payload.get("format_version") != 1:
                raise ValueError("未対応のプロジェクト形式です。")
            for member in package.infolist():
                if Path(member.filename).is_absolute() or ".." in Path(member.filename).parts:
                    raise ValueError("プロジェクト内に不正なパスがあります。")
            old_project = payload["project"]
            new_id = str(uuid.uuid4())
            stamp = datetime.now().strftime("%Y%m%d")
            new_study_id = f"ST-{stamp}-{new_id[:6].upper()}"
            timestamp = now_iso()
            project_columns = [
                "id", "study_id", "name", "idea", "purpose", "hypothesis", "design",
                "primary_outcome", "secondary_outcomes", "stage", "plan_status", "analysis_status",
                "structured_design_json", "plan_draft_json", "required_variables_json",
                "unresolved_json", "statistician_questions_json", "created_at", "updated_at",
            ]
            project_values = []
            for column in project_columns:
                if column == "id":
                    project_values.append(new_id)
                elif column == "study_id":
                    project_values.append(new_study_id)
                elif column == "name":
                    project_values.append(f"{old_project.get('name', '名称未設定')}（取込）")
                elif column in {"created_at", "updated_at"}:
                    project_values.append(timestamp)
                else:
                    project_values.append(old_project.get(column, "[]" if column.endswith("_json") and column in {"required_variables_json", "unresolved_json", "statistician_questions_json"} else "{}" if column.endswith("_json") else ""))
            data_file_map: dict[str, str] = {}
            with self.database.transaction() as connection:
                connection.execute(
                    f"INSERT INTO projects({', '.join(project_columns)}) VALUES ({', '.join('?' for _ in project_columns)})",
                    project_values,
                )
                for row in payload.get("tables", {}).get("brainstorm_entries", []):
                    connection.execute(
                        "INSERT INTO brainstorm_entries(project_id, role, question_key, content, created_at) VALUES (?, ?, ?, ?, ?)",
                        (new_id, row["role"], row.get("question_key"), row["content"], row["created_at"]),
                    )
                for row in payload.get("tables", {}).get("analysis_plan_versions", []):
                    connection.execute(
                        """INSERT INTO analysis_plan_versions(project_id, version, change_type, change_summary,
                           plan_json, checksum_sha256, finalized_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (new_id, row["version"], row["change_type"], row["change_summary"], row["plan_json"], row["checksum_sha256"], row["finalized_at"]),
                    )
                for row in payload.get("tables", {}).get("sample_size_runs", []):
                    connection.execute(
                        "INSERT INTO sample_size_runs(id, project_id, method, inputs_json, result_json, code, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (str(uuid.uuid4()), new_id, row["method"], row["inputs_json"], row["result_json"], row["code"], row["created_at"]),
                    )
                for row in payload.get("tables", {}).get("data_files", []):
                    new_file_id = str(uuid.uuid4())
                    data_file_map[row["id"]] = new_file_id
                    connection.execute(
                        """INSERT INTO data_files(id, project_id, original_path, file_name, file_type, sha256,
                           size_bytes, columns_json, row_count, registered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (new_file_id, new_id, row["original_path"], row["file_name"], row["file_type"], row["sha256"], row["size_bytes"], row["columns_json"], row["row_count"], row["registered_at"]),
                    )
                for row in payload.get("tables", {}).get("column_mappings", []):
                    mapped_file = data_file_map.get(row["data_file_id"])
                    if mapped_file:
                        connection.execute(
                            "INSERT INTO column_mappings(project_id, data_file_id, mapping_json, created_at) VALUES (?, ?, ?, ?)",
                            (new_id, mapped_file, row["mapping_json"], row["created_at"]),
                        )
                for row in payload.get("tables", {}).get("validation_runs", []):
                    mapped_file = data_file_map.get(row["data_file_id"])
                    if mapped_file:
                        connection.execute(
                            "INSERT INTO validation_runs(id, project_id, data_file_id, result_json, created_at) VALUES (?, ?, ?, ?, ?)",
                            (str(uuid.uuid4()), new_id, mapped_file, row["result_json"], row["created_at"]),
                        )
                for row in payload.get("tables", {}).get("analysis_runs", []):
                    mapped_file = data_file_map.get(row["input_file_id"])
                    if mapped_file:
                        connection.execute(
                            """INSERT INTO analysis_runs(id, project_id, plan_version, classification, method,
                               input_file_id, input_hash, variables_json, exclusions_json, missing_handling,
                               result_json, warnings_json, error_text, code, r_code, runtime_json,
                               graph_paths_json, executed_at)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (str(uuid.uuid4()), new_id, row.get("plan_version"), row["classification"], row["method"], mapped_file, row["input_hash"], row["variables_json"], row["exclusions_json"], row["missing_handling"], row["result_json"], row["warnings_json"], row.get("error_text"), row["code"], row.get("r_code", ""), row["runtime_json"], "[]", row["executed_at"]),
                        )
                connection.execute(
                    "INSERT INTO update_history(project_id, action, details, created_at) VALUES (?, ?, ?, ?)",
                    (new_id, "プロジェクト取込", f"共通形式Version {payload['format_version']}から取込", timestamp),
                )
            artifact_dir = self.paths.results / new_id
            for member in package.infolist():
                if member.filename.startswith("artifacts/") and not member.is_dir():
                    artifact_dir.mkdir(parents=True, exist_ok=True)
                    destination = artifact_dir / Path(member.filename).name
                    with package.open(member) as source_handle, destination.open("wb") as destination_handle:
                        shutil.copyfileobj(source_handle, destination_handle)
        return self.projects.get_project(new_id)
