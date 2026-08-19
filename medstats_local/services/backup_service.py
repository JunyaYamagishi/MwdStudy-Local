from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from medstats_local.config import AppPaths
from medstats_local.database import Database


MAGIC = b"MEDSTUDY-BACKUP-V1\n"
KDF_ITERATIONS = 600_000


class BackupService:
    """OpenSSL AES-256-CBC + PBKDF2にHMAC認証を加えた手動バックアップ。"""

    def __init__(self, database: Database, paths: AppPaths):
        self.database = database
        self.paths = paths

    @staticmethod
    def _openssl() -> str:
        executable = shutil.which("openssl")
        if not executable:
            raise RuntimeError(
                "暗号化バックアップにはOpenSSLが必要です。"
                "現在の環境では見つかりません。バックアップは作成されていません。"
            )
        return executable

    def create_encrypted_backup(self, destination: Path, password: str) -> Path:
        if len(password) < 12:
            raise ValueError("バックアップ用パスワードは12文字以上にしてください。")
        destination = destination.expanduser().resolve()
        if destination.suffix.lower() != ".msbackup":
            destination = destination.with_suffix(".msbackup")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="medstudy-backup-") as temp_name:
            temp = Path(temp_name)
            snapshot = temp / "medstudy.sqlite3"
            archive = temp / "payload.zip"
            encrypted = temp / "payload.enc"
            self.database.backup_to(snapshot)
            manifest = {
                "format": "medstudy-encrypted-backup",
                "version": 1,
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "contains_source_data": False,
                "note": "登録データ本体は含まず、DB・解析結果・集計グラフだけを含みます。",
            }
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
                package.write(snapshot, "medstudy.sqlite3")
                package.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                if self.paths.results.exists():
                    for path in self.paths.results.rglob("*"):
                        if path.is_file():
                            package.write(path, Path("results") / path.relative_to(self.paths.results))
            completed = subprocess.run(
                [
                    self._openssl(),
                    "enc",
                    "-aes-256-cbc",
                    "-pbkdf2",
                    "-iter",
                    str(KDF_ITERATIONS),
                    "-salt",
                    "-in",
                    str(archive),
                    "-out",
                    str(encrypted),
                    "-pass",
                    "stdin",
                ],
                input=(password + "\n").encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if completed.returncode != 0:
                raise RuntimeError("OpenSSLによる暗号化に失敗しました。")
            payload = encrypted.read_bytes()
            auth_salt = os.urandom(16)
            auth_key = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), auth_salt, KDF_ITERATIONS, dklen=32
            )
            tag = hmac.new(auth_key, payload, hashlib.sha256).digest()
            temporary_destination = destination.with_suffix(destination.suffix + ".partial")
            temporary_destination.write_bytes(
                MAGIC + KDF_ITERATIONS.to_bytes(4, "big") + auth_salt + tag + payload
            )
            os.replace(temporary_destination, destination)
        return destination

    def restore_encrypted_backup(self, source: Path, password: str) -> Path:
        source = source.expanduser().resolve()
        raw = source.read_bytes()
        header_length = len(MAGIC) + 4 + 16 + 32
        if len(raw) <= header_length or not raw.startswith(MAGIC):
            raise ValueError("MedStudy Localの暗号化バックアップではありません。")
        offset = len(MAGIC)
        iterations = int.from_bytes(raw[offset : offset + 4], "big")
        if iterations < 100_000 or iterations > 5_000_000:
            raise ValueError("バックアップの暗号化設定が不正です。")
        offset += 4
        auth_salt = raw[offset : offset + 16]
        offset += 16
        expected_tag = raw[offset : offset + 32]
        payload = raw[offset + 32 :]
        auth_key = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), auth_salt, iterations, dklen=32
        )
        actual_tag = hmac.new(auth_key, payload, hashlib.sha256).digest()
        if not hmac.compare_digest(expected_tag, actual_tag):
            raise ValueError("パスワードが違うか、バックアップが破損・改変されています。")
        with tempfile.TemporaryDirectory(prefix="medstudy-restore-") as temp_name:
            temp = Path(temp_name)
            encrypted = temp / "payload.enc"
            archive = temp / "payload.zip"
            extract_dir = temp / "extracted"
            encrypted.write_bytes(payload)
            completed = subprocess.run(
                [
                    self._openssl(),
                    "enc",
                    "-d",
                    "-aes-256-cbc",
                    "-pbkdf2",
                    "-iter",
                    str(iterations),
                    "-in",
                    str(encrypted),
                    "-out",
                    str(archive),
                    "-pass",
                    "stdin",
                ],
                input=(password + "\n").encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if completed.returncode != 0:
                raise ValueError("バックアップを復号できませんでした。")
            with zipfile.ZipFile(archive) as package:
                for member in package.infolist():
                    target = (extract_dir / member.filename).resolve()
                    if not target.is_relative_to(extract_dir.resolve()):
                        raise ValueError("バックアップ内に不正なパスがあります。")
                package.extractall(extract_dir)
            restored_db = extract_dir / "medstudy.sqlite3"
            if not restored_db.is_file():
                raise ValueError("バックアップにデータベースがありません。")
            recovery = self.paths.backups / f"pre_restore_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
            self.database.backup_to(recovery)
            self.database.restore_from(restored_db)
            restored_results = extract_dir / "results"
            if restored_results.exists():
                for item in restored_results.rglob("*"):
                    if item.is_file():
                        destination = self.paths.results / item.relative_to(restored_results)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(item, destination)
        return recovery
