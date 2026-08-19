from __future__ import annotations

import argparse
from pathlib import Path

from medstats_local.database import Database
from medstats_local.engines.advisor import LocalResearchAdvisor
from medstats_local.services.project_service import ProjectService, now_iso


def add_correction(database_path: Path, study_id: str, question: str) -> bool:
    database = Database(database_path)
    service = ProjectService(database)
    project = next((item for item in service.list_projects() if item["study_id"] == study_id), None)
    if project is None:
        raise KeyError(f"研究ID {study_id} が見つかりません。")

    with database.read() as connection:
        question_row = connection.execute(
            """SELECT id FROM brainstorm_entries
               WHERE project_id = ? AND role = 'user' AND content = ?
               ORDER BY id DESC LIMIT 1""",
            (project["id"], question),
        ).fetchone()
        if question_row is None:
            raise ValueError("訂正対象の利用者質問が見つかりません。")
        existing = connection.execute(
            """SELECT id FROM brainstorm_entries
               WHERE project_id = ? AND role = 'assistant' AND question_key = 'advisor_correction'
                 AND id > ? ORDER BY id LIMIT 1""",
            (project["id"], question_row["id"]),
        ).fetchone()
    if existing is not None:
        return False

    answer = LocalResearchAdvisor().answer(question, project)
    content = "訂正：前の回答は質問の意図を正しく判定できていませんでした。\n\n回答：\n" + answer
    timestamp = now_iso()
    with database.transaction() as connection:
        connection.execute(
            """INSERT INTO brainstorm_entries(project_id, role, question_key, content, created_at)
               VALUES (?, 'assistant', 'advisor_correction', ?, ?)""",
            (project["id"], content, timestamp),
        )
        connection.execute(
            "UPDATE projects SET stage = '壁打ち中', updated_at = ? WHERE id = ?",
            (timestamp, project["id"]),
        )
        connection.execute(
            """INSERT INTO update_history(project_id, action, details, created_at)
               VALUES (?, '壁打ち回答の訂正', '質問分類を見直して回答を追加', ?)""",
            (project["id"], timestamp),
        )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="誤分類された壁打ち回答の後へ訂正回答を追加します。")
    parser.add_argument("database", type=Path)
    parser.add_argument("study_id")
    parser.add_argument("question")
    arguments = parser.parse_args()
    changed = add_correction(arguments.database, arguments.study_id, arguments.question)
    print("訂正回答を追加しました。" if changed else "すでに訂正済みです。")


if __name__ == "__main__":
    main()
