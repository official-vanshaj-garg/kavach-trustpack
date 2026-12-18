"""Initialize local demo database, Ed25519 publisher key, trust registry, and accounts.

Never overwrites an existing database unless --reset --yes is explicitly passed.
Private keys and SQLite databases live under data/ (gitignored).
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.auth import hash_password
from backend.app.config import REPO_ROOT, get_settings
from backend.app.db import connect, init_db, write_tx

DEFAULT_PUBLISHER_ID = "demo-publisher"
DEFAULT_KEY_ID = "demo-publisher-key-1"
DEFAULT_KEY_PATH = REPO_ROOT / "data" / "keys" / f"{DEFAULT_KEY_ID}.ed25519"


def ensure_publisher_keypair(key_path: Path = DEFAULT_KEY_PATH) -> tuple[Ed25519PrivateKey, str]:
    """Load existing Ed25519 private key or generate one with restricted permissions."""
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        raw = key_path.read_bytes()
        private_key = Ed25519PrivateKey.from_private_bytes(raw)
    else:
        private_key = Ed25519PrivateKey.generate()
        raw = private_key.private_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PrivateFormat.Raw,
            encryption_algorithm=serialization.NoEncryption(),
        )
        key_path.write_bytes(raw)
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass

    pub_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return private_key, base64.b64encode(pub_bytes).decode("ascii")


def write_trust_registry(registry_path: Path, public_key_b64: str) -> None:
    """Write the local trusted publisher registry separately from packages."""
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    entries = [
        {
            "publisher_id": DEFAULT_PUBLISHER_ID,
            "key_id": DEFAULT_KEY_ID,
            "public_key_b64": public_key_b64,
            "allowed_collections": ["winter-public", "reviewer-training"],
            "allowed_access": ["public", "reviewer"],
            "enabled": True,
        }
    ]
    registry_path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")


def upsert_demo_users(
    db_path: Path,
    *,
    reader_password: str,
    reviewer_password: str,
) -> None:
    """Insert or update the two local demo accounts with AuthService-compatible Argon2id hashes."""
    accounts = [
        ("reader-01", "demo-reader", hash_password(reader_password), "reader", 1),
        ("reviewer-01", "demo-reviewer", hash_password(reviewer_password), "reviewer", 1),
    ]
    with connect(db_path) as conn:
        with write_tx(conn):
            for uid, username, pw_hash, role, enabled in accounts:
                conn.execute(
                    """
                    INSERT INTO users(id, username, password_hash, role, enabled)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        username = excluded.username,
                        password_hash = excluded.password_hash,
                        role = excluded.role,
                        enabled = excluded.enabled;
                    """,
                    (uid, username, pw_hash, role, enabled),
                )


def _resolve_password(cli_val: str | None, env_name: str, prompt: str) -> str:
    if cli_val:
        return cli_val
    env_val = os.environ.get(env_name)
    if env_val:
        return env_val
    pw = getpass.getpass(prompt)
    if not pw:
        raise SystemExit(f"Password cannot be empty ({env_name}).")
    return pw


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize KAVACH TrustPack local demo state.")
    parser.add_argument("--reset", action="store_true", help="Delete existing SQLite DB before init.")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive reset.")
    parser.add_argument("--reader-password", help="Password for local demo-reader account.")
    parser.add_argument("--reviewer-password", help="Password for local demo-reviewer account.")
    args = parser.parse_args()

    settings = get_settings()
    if args.reset:
        if not args.yes:
            raise SystemExit("Refusing --reset without explicit --yes confirmation.")
        for suffix in ("", "-wal", "-shm", "-journal"):
            candidate = Path(f"{settings.db_path}{suffix}")
            if candidate.exists():
                candidate.unlink()

    init_db(settings.db_path, invalidate_sessions=True)
    _, pub_b64 = ensure_publisher_keypair(DEFAULT_KEY_PATH)
    write_trust_registry(settings.trust_registry_path, pub_b64)

    reader_pw = _resolve_password(
        args.reader_password, "KAVACH_DEMO_READER_PASSWORD", "Set local demo-reader password: "
    )
    reviewer_pw = _resolve_password(
        args.reviewer_password, "KAVACH_DEMO_REVIEWER_PASSWORD", "Set local demo-reviewer password: "
    )
    upsert_demo_users(settings.db_path, reader_password=reader_pw, reviewer_password=reviewer_pw)

    print(f"Initialized DB: {settings.db_path}")
    print(f"Initialized trust registry: {settings.trust_registry_path}")
    print(f"Publisher key_id: {DEFAULT_KEY_ID} (public key exported to registry)")


if __name__ == "__main__":
    main()
