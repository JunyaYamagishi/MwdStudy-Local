from __future__ import annotations

import ast
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from medstats_local.database import Database
from medstats_local.engines.statistics import StatisticalEngine
from medstats_local.services.project_service import ProjectService


class SecurityBoundaryTests(unittest.TestCase):
    def test_application_has_no_network_client_imports(self) -> None:
        forbidden = {"requests", "httpx", "urllib3", "aiohttp", "websocket"}
        imported: set[str] = set()
        for path in Path("medstats_local").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
        self.assertFalse(imported & forbidden, imported & forbidden)

    def test_core_workflow_never_connects_to_network(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, patch.object(
            socket.socket, "connect", side_effect=AssertionError("network access attempted")
        ):
            service = ProjectService(Database(Path(temporary) / "db.sqlite3"))
            project = service.create_project("オフライン試験")
            result = StatisticalEngine().run(
                "descriptive", pd.DataFrame({"value": [1, 2, 3]}), {"variables": ["value"]}
            )
            self.assertEqual(project["name"], "オフライン試験")
            self.assertEqual(result["n_analyzed"], 3)


if __name__ == "__main__":
    unittest.main()
