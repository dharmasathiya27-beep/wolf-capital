"""Create private configuration and append missing V2 keys without replacing values."""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


def read_values(path: Path) -> dict[str, str]:
    values = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.lstrip().startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip().strip("\"'")
    return values


def read_token(path: Path) -> str:
    return read_values(path).get("API_TOKEN", "")


def create_private_file(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w") as file:
        file.write(content)
    return True


def dotenv_line(key: str, value: str) -> str:
    # Single quotes prevent Compose from expanding dollar signs in PBKDF2 hashes.
    return f"{key}='{value}'\n" if "$" in value else f"{key}={value}\n"


def append_missing(path: Path, values: dict[str, str]) -> None:
    existing = read_values(path)
    additions = {key: value for key, value in values.items() if key not in existing}
    if additions:
        with path.open("a") as file:
            file.write("\n# V2 additions. DATABASE_URL is retained only for legacy import.\n")
            for key, value in additions.items():
                file.write(dotenv_line(key, value))
        os.chmod(path, 0o600)
        print(f"Appended {len(additions)} missing keys to {path.relative_to(ROOT)}.")


def main() -> None:
    env = ROOT / ".env"
    existing = read_values(env)
    password_path = ROOT / ".initial-password"
    if not existing.get("OWNER_PASSWORD_HASH"):
        create_private_file(password_path, secrets.token_urlsafe(24) + "\n")
        password = password_path.read_text().strip()
        if not password:
            raise SystemExit("The private .initial-password file is empty; correct it first.")
        salt = secrets.token_bytes(16)
        derived = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000).hex()
        owner_hash = f"pbkdf2_sha256$600000${salt.hex()}${derived}"
        print("Initial login password is stored in .initial-password (0600); it is not printed.")
    else:
        owner_hash = existing["OWNER_PASSWORD_HASH"]
    mongo_password = existing.get("MONGO_PASSWORD") or secrets.token_urlsafe(32)
    redis_password = existing.get("REDIS_PASSWORD") or secrets.token_urlsafe(32)
    mongo_user = existing.get("MONGO_USER", "wolf")
    database = existing.get("MONGODB_DATABASE", "wolfcapital")
    generated = {
        "API_TOKEN": existing.get("API_TOKEN") or secrets.token_urlsafe(36),
        "OWNER_PASSWORD_HASH": owner_hash,
        "SESSION_SECRET": existing.get("SESSION_SECRET") or secrets.token_urlsafe(48),
        "MONGO_USER": mongo_user,
        "MONGO_PASSWORD": mongo_password,
        "MONGO_ROOT_USER": existing.get("MONGO_ROOT_USER", "wolf_admin"),
        "MONGO_ROOT_PASSWORD": existing.get("MONGO_ROOT_PASSWORD") or secrets.token_urlsafe(32),
        "MONGODB_DATABASE": database,
        "MONGODB_URI": (
            f"mongodb://{quote(mongo_user, safe='')}:{quote(mongo_password, safe='')}"
            f"@127.0.0.1:27017/{database}?authSource={database}"
            "&replicaSet=rs0&directConnection=true"
        ),
        "REDIS_PASSWORD": redis_password,
        "REDIS_URL": f"redis://:{quote(redis_password, safe='')}@127.0.0.1:6379/0",
        "PARQUET_DIRECTORY": "data/parquet",
        "REQUIRE_REDIS": "false",
        "AI_PROVIDER": "disabled",
        "SCHEDULE_DAILY": "0 18 * * mon-fri",
        "SCHEDULE_WEEKLY": "0 10 * * sun",
        "SCHEDULE_MONTHLY": "0 10 1 * *",
        "SCHEDULER_TIMEZONE": "Europe/London",
    }
    if not env.exists():
        lines = []
        for line in (ROOT / ".env.example").read_text().splitlines():
            key, separator, _ = line.partition("=")
            lines.append(
                dotenv_line(key, generated[key]).rstrip("\n")
                if separator and key in generated
                else line
            )
        create_private_file(env, "\n".join(lines) + "\n")
        print("Created .env (0600).")
    append_missing(env, generated)
    values = read_values(env)
    for key in ("API_TOKEN", "SESSION_SECRET", "OWNER_PASSWORD_HASH"):
        if len(values.get(key, "")) < 24:
            raise SystemExit(f"Existing {key} is empty or too short; set it manually, then rerun.")
    frontend = ROOT / "frontend" / ".env.local"
    if not frontend.exists():
        create_private_file(
            frontend, "# Server-only configuration; never use NEXT_PUBLIC_ for secrets.\n"
        )
    append_missing(
        frontend,
        {
            "BACKEND_URL": "http://localhost:8000",
            "API_TOKEN": values["API_TOKEN"],
            "SESSION_SECRET": values["SESSION_SECRET"],
            "APP_URL": "http://localhost:3000",
        },
    )
    frontend_values = read_values(frontend)
    for key in ("API_TOKEN", "SESSION_SECRET"):
        if frontend_values.get(key) != values[key]:
            print(f"Existing frontend {key} differs; align it manually before starting.")
    print(
        "Private configuration ready. Existing values were preserved; review .env before starting."
    )


if __name__ == "__main__":
    main()
