# =============================================================================
# Модуль: scripts/developer_account.py
# Назначение: Локальное создание и управление профилем разработчика.
# Входные данные: Параметры разработчика и локальные настройки профиля.
# Выходные данные: Учётная запись разработчика в хранилище приложения.
# Зависимости: dashboard.services.accounts.
# Версия: 0.9
# =============================================================================
"""Локальное управление профилем разработчика."""

import argparse
import os
from pathlib import Path
import secrets
import string
import subprocess

from werkzeug.security import generate_password_hash

from dashboard.services.accounts import DEVELOPER, connect, profile_dir


def credential_path():
    return profile_dir() / ("developer.dpapi" if os.name == "nt" else "developer.private")


def windows(script, content):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    proc = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                           "$ErrorActionPreference='Stop'; " + script],
                          input=content, text=True, capture_output=True,
                          env={**os.environ, "PSModulePath": str(shell.parent / "Modules")})
    if proc.returncode:
        raise RuntimeError("Windows не удалось обработать пароль.")
    return proc.stdout.strip()


def create():
    db = connect()
    path = credential_path()
    created = False
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE login=?", (DEVELOPER,)).fetchone():
            return False
        groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@%-_")
        while True:
            password = "".join(secrets.choice("".join(groups)) for _ in range(32))
            if all(any(c in group for c in password) for group in groups):
                break
        stored = password
        if os.name == "nt":
            stored = windows("$s=ConvertTo-SecureString ([Console]::In.ReadToEnd()) -AsPlainText -Force; "
                             "ConvertFrom-SecureString $s", password)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(fd, "w", encoding="ascii") as file:
            file.write(stored)
            file.flush()
            os.fsync(file.fileno())
        db.execute("INSERT INTO users(login,password_hash,role) VALUES (?,?,?)",
                   (DEVELOPER, generate_password_hash(password), "developer"))
        db.commit()
        return True
    except BaseException:
        db.rollback()
        if created:
            path.unlink(missing_ok=True)
        raise
    finally:
        db.close()


def copy_password():
    if os.name != "nt":
        raise SystemExit("Пароль доступен владельцу файла " + str(credential_path()))
    windows("$s=ConvertTo-SecureString ([Console]::In.ReadToEnd()); "
            "Set-Clipboard -Value ([Net.NetworkCredential]::new('', $s).Password)",
            credential_path().read_text(encoding="ascii"))
    print("Пароль скопирован. Вставьте его в поле входа и очистите буфер обмена.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "copy"])
    args = parser.parse_args()
    if args.action == "copy":
        copy_password()
    elif create():
        print("Создан профиль " + DEVELOPER)
    else:
        print("Профиль уже существует.")
