import os
import secrets
from getpass import getpass
from pathlib import Path

from cryptography.fernet import Fernet

if Path(".env").exists():
    raise SystemExit("Файл .env уже существует")
pw = getpass("Новый пароль администратора (12+ символов, ввод скрыт): ")
if (
    len(pw) < 12
    or pw != pw.strip()
    or any(c in pw for c in "#$\\\"'")
    or pw != getpass("Повторите пароль: ")
):
    raise SystemExit(
        "Проверьте пароль. Исключите кавычки, #, $, обратную косую черту и пробелы по краям."
    )
data = (
    Path(".env.example")
    .read_text()
    .replace("ADMIN_PASSWORD=", "ADMIN_PASSWORD=" + pw)
    .replace("SECRET_KEY=", "SECRET_KEY=" + secrets.token_urlsafe(48))
    .replace("SMTP_KEY=", "SMTP_KEY=" + Fernet.generate_key().decode())
)
with open(
    os.open(".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf8"
) as f:
    f.write(data)
print("Готово. Не публикуйте .env")
