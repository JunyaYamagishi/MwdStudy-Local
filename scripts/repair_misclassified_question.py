from __future__ import annotations

import argparse
from pathlib import Path

from medstats_local.database import Database
from medstats_local.engines.advisor import LocalResearchAdvisor
from medstats_local.services.project_service import ProjectService, json_dumps, now_iso


def repair(database_path: Path, study_id: str, guided_key: str, question: str) -> bool:
    database = Database(database_path)
    service = ProjectService(database)
    project = next((item for item in service.list_projects() if item["study_id"] == study_id), None)
    if project is None:
        raise KeyError(f"研究ID {study_id} が見つかりません。")

    design = dict(project["structured_design"])
    if design.get(guided_key) != question:
        if guided_key not in design:
            return False
        raise ValueError("現在の構造化回答が指定した質問文と一致しないため、変更しませんでした。")

    with database.read() as connection:
        row = connection.execute(
            """SELECT id FROM brainstorm_entries
               WHERE project_id = ? AND role = 'user' AND question_key = ? AND content = ?
               ORDER BY id DESC LIMIT 1""",
            (project["id"], guided_key, question),
        ).fetchone()
    if row is None:
        raise ValueError("対応する壁打ち履歴が見つからないため、変更しませんでした。")

    response = LocalResearchAdvisor().answer(question, project)
    design.pop(guided_key)
    timestamp = now_iso()
    with database.transaction() as connection:
        connection.execute(
            "UPDATE projects SET structured_design_json = ?, updated_at = ? WHERE id = ?",
            (json_dumps(design), timestamp, project["id"]),
        )
        connection.execute(
            "UPDATE brainstorm_entries SET question_key = 'user_question' WHERE id = ?",
            (row["id"],),
        )
        connection.execute(
            """INSERT INTO brainstorm_entries(project_id, role, question_key, content, created_at)
               VALUES (?, 'assistant', 'advisor_answer', ?, ?)""",
            (project["id"], "回答：\n" + response, timestamp),
        )
        connection.execute(
            """INSERT INTO update_history(project_id, action, details, created_at)
               VALUES (?, ?, ?, ?)""",
            (project["id"], "壁打ち質問の分類修正", f"{guided_key}の回答を利用者質問へ戻した", timestamp),
        )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="ガイド回答として誤登録された質問を安全に戻します。")
    parser.add_argument("database", type=Path)
    parser.add_argument("study_id")
    parser.add_argument("guided_key")
    parser.add_argument("question")
    arguments = parser.parse_args()
    changed = repair(arguments.database, arguments.study_id, arguments.guided_key, arguments.question)
    print("修正しました。" if changed else "すでに修正済みです。")


if __name__ == "__main__":
    main()
