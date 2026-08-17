from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from medstats_local.config import AppPaths
from medstats_local.database import Database, MIGRATION_1
from medstats_local.engines.r_code import RCodeGenerator
from medstats_local.engines.sample_size import SampleSizeEngine
from medstats_local.engines.statistics import StatisticalEngine
from medstats_local.engines.validation import DataValidationEngine
from medstats_local.services.data_service import load_tabular
from medstats_local.services.backup_service import BackupService
from medstats_local.services.exchange_service import ProjectExchangeService
from medstats_local.services.project_service import ProjectService


class CoreWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.paths = AppPaths(root, root / "db.sqlite3", root / "results", root / "backups", root / "logs")
        self.paths.ensure()
        self.database = Database(self.paths.database)
        self.service = ProjectService(self.database)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_existing_version1_database_adds_r_code_without_losing_data(self) -> None:
        old_path = Path(self.temporary.name) / "old-v1.sqlite3"
        connection = sqlite3.connect(old_path)
        try:
            connection.executescript(MIGRATION_1)
            connection.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (1, datetime('now'))"
            )
            connection.execute(
                """INSERT INTO projects(
                    id, study_id, name, created_at, updated_at
                ) VALUES ('project-old', 'ST-OLD', '既存研究', datetime('now'), datetime('now'))"""
            )
            connection.commit()
        finally:
            connection.close()

        migrated = Database(old_path)
        with migrated.read() as connection:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(analysis_runs)")
            }
            versions = {
                row[0] for row in connection.execute("SELECT version FROM schema_migrations")
            }
            project_name = connection.execute(
                "SELECT name FROM projects WHERE id = 'project-old'"
            ).fetchone()[0]
        self.assertIn("r_code", columns)
        self.assertEqual(versions, {1, 2})
        self.assertEqual(project_name, "既存研究")

    def test_project_plan_versions_are_immutable(self) -> None:
        project = self.service.create_project("人工研究", "2群を比較")
        plan = {"primary_analysis": "Welchのt検定"}
        variables = [{"role": "主要評価項目", "name": "score", "data_type": "連続", "required": True}]
        self.service.save_plan_draft(project["id"], plan, variables)
        first = self.service.finalize_plan(project["id"], plan, "初回")
        self.assertEqual(first["version"], "1.0")
        revised = {"primary_analysis": "Welchのt検定", "missing_plan": "完全ケース"}
        second = self.service.finalize_plan(project["id"], revised, "欠測の定義を追加", "minor")
        self.assertEqual(second["version"], "1.1")
        with self.assertRaises(sqlite3.DatabaseError):
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE analysis_plan_versions SET version = '9.9' WHERE project_id = ? AND version = '1.0'",
                    (project["id"],),
                )

    def test_sample_size_uses_noncentral_t(self) -> None:
        result = SampleSizeEngine().two_sample_means(5, 10, 0.05, 0.8, 0.10)
        self.assertEqual(result["analysis_n_per_group"], 64)
        self.assertEqual(result["analysis_n_total"], 128)
        self.assertEqual(result["final_registration_n_per_group"], 72)
        self.assertEqual(result["final_registration_total"], 144)
        self.assertGreaterEqual(result["achieved_power"], 0.8)
        self.assertEqual(result["code_language"], "R")
        self.assertIn("RStudio用", result["code"])
        self.assertIn("final_registration_n_per_group", result["code"])

    def test_validation_detects_mapping_and_value_errors(self) -> None:
        data = pd.DataFrame({"id": [1, 1, 3], "num": [5, 12, -1], "den": [10, 10, 0], "group": ["A", " A", None]})
        specs = [
            {"role": "識別子", "name": "subject", "data_type": "カテゴリ", "required": True},
            {"role": "分子", "name": "numerator", "data_type": "整数", "required": True, "minimum": 0},
            {"role": "分母", "name": "denominator", "data_type": "整数", "required": True, "minimum": 1},
            {"role": "群", "name": "arm", "data_type": "カテゴリ", "required": True},
            {"role": "主要評価項目", "name": "missing_required", "data_type": "連続", "required": True},
        ]
        mapping = {"subject": "id", "numerator": "num", "denominator": "den", "arm": "group"}
        result = DataValidationEngine().validate(data, specs, mapping)
        self.assertFalse(result["can_run_as_planned"])
        messages = " ".join(issue["message"] for issue in result["issues"])
        self.assertIn("対応づけ", messages)
        self.assertIn("矛盾", messages)
        self.assertIn("重複した識別子", messages)

    def test_previous_mapping_is_reused_only_when_all_columns_exist(self) -> None:
        project = self.service.create_project("列対応の再利用")
        first = Path(self.temporary.name) / "first.csv"
        first.write_text("subject_id,score\nA,10\n", encoding="utf-8")
        data = load_tabular(first)
        registered = self.service.register_data_file(project["id"], first, data.columns, len(data))
        mapping = {"subject": "subject_id", "outcome": "score"}
        self.service.save_mapping(project["id"], registered["id"], mapping)
        self.assertEqual(
            self.service.latest_compatible_mapping(project["id"], ["subject_id", "score"]),
            mapping,
        )
        self.assertEqual(
            self.service.latest_compatible_mapping(project["id"], ["subject_id"]),
            {},
        )

    def test_encrypted_backup_roundtrip_and_wrong_password(self) -> None:
        project = self.service.create_project("バックアップ対象")
        backup = BackupService(self.database, self.paths)
        destination = backup.create_encrypted_backup(Path(self.temporary.name) / "test.msbackup", "long-password-123")
        raw = destination.read_bytes()
        self.assertNotIn("バックアップ対象".encode("utf-8"), raw)
        self.service.create_project("復元前に追加")
        with self.assertRaises(ValueError):
            backup.restore_encrypted_backup(destination, "wrong-password-123")
        recovery = backup.restore_encrypted_backup(destination, "long-password-123")
        self.assertTrue(recovery.exists())
        self.assertEqual([p["name"] for p in self.service.list_projects()], [project["name"]])

    def test_portable_project_export_import(self) -> None:
        project = self.service.create_project("移送対象", "人工研究")
        self.service.add_brainstorm_entry(project["id"], "user", "人工的な相談")
        exchange = ProjectExchangeService(self.database, self.service, self.paths)
        package = exchange.export_project(project["id"], Path(self.temporary.name) / "project.msproj")
        imported = exchange.import_project(package)
        self.assertNotEqual(imported["id"], project["id"])
        self.assertIn("（取込）", imported["name"])
        self.assertEqual(len(self.service.list_projects()), 2)

    def test_mvp_end_to_end_with_synthetic_data(self) -> None:
        project = self.service.create_project("架空2群研究", "人工データで検証", "2群観察研究")
        plan = {"primary_analysis": "nutrition_scoreをgroupでWelchのt検定"}
        specs = [
            {"role": "群", "name": "group", "data_type": "カテゴリ", "required": True, "allowed_values": ["control", "intervention"]},
            {"role": "主要評価項目", "name": "nutrition_score", "data_type": "連続", "required": True, "minimum": 0, "maximum": 100},
        ]
        self.service.save_plan_draft(project["id"], plan, specs)
        finalized = self.service.finalize_plan(project["id"], plan, "初回")
        source = Path(__file__).resolve().parent.parent / "sample_data" / "synthetic_two_group.csv"
        data = load_tabular(source)
        registered = self.service.register_data_file(project["id"], source, data.columns, len(data))
        mapping = {"group": "group", "nutrition_score": "nutrition_score"}
        self.service.save_mapping(project["id"], registered["id"], mapping)
        validation = DataValidationEngine().validate(data, specs, mapping)
        self.service.save_validation(project["id"], registered["id"], validation)
        self.assertTrue(validation["can_run_as_planned"])
        params = {"outcome": "nutrition_score", "group": "group"}
        engine = StatisticalEngine()
        result = engine.run("two_group_continuous", data, params)
        code = engine.build_reproducible_code(source, "two_group_continuous", params)
        r_code = RCodeGenerator().build(
            source,
            "two_group_continuous",
            params,
            registered["sha256"],
        )
        run_id = self.service.save_analysis_run(
            project["id"],
            registered,
            "2群の連続値比較",
            "計画済み解析",
            params,
            result,
            code,
            r_code=r_code,
        )
        self.assertEqual(finalized["version"], "1.0")
        self.assertEqual(result["n_analyzed"], 78)
        saved_run = self.service.list_analysis_runs(project["id"])[0]
        self.assertEqual(saved_run["id"], run_id)
        self.assertIn("RStudio用・スタンドアロン完全版解析コード", saved_run["r_code"])


if __name__ == "__main__":
    unittest.main()
