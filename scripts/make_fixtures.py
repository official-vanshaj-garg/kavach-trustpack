"""Offline TrustPack v1 generator for positive and negative demonstration fixtures.

Reads reviewed source JSON from demo/content/ and writes signed .kavach files
into demo/signed/ (gitignored).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.config import REPO_ROOT
from backend.app.db import utc_now_iso
from backend.app.services.trust import FORMAT_ID, SIGNING_DOMAIN
from scripts.init_demo import (
    DEFAULT_KEY_ID,
    DEFAULT_KEY_PATH,
    DEFAULT_PUBLISHER_ID,
    ensure_publisher_keypair,
)


def build_signed_pack(
    content: dict[str, Any],
    *,
    private_key: Ed25519PrivateKey,
    publisher_id: str = DEFAULT_PUBLISHER_ID,
    key_id: str = DEFAULT_KEY_ID,
    issued_at: str,
    expires_at: str,
    override_version: int | None = None,
    override_collection_id: str | None = None,
    override_access: str | None = None,
    tamper_text: bool = False,
    corrupt_hash: bool = False,
    bad_signature: bool = False,
) -> bytes:
    """Serialize payload once to UTF-8, sign exact bytes, and wrap in TrustPack v1 envelope."""
    docs = []
    for idx, raw_doc in enumerate(content["documents"]):
        text = str(raw_doc["text"])
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if corrupt_hash and idx == 0:
            sha = "0" * 64
        docs.append(
            {
                "doc_id": raw_doc["doc_id"],
                "title": raw_doc["title"],
                "source_name": raw_doc["source_name"],
                "source_url": raw_doc["source_url"],
                "source_section": raw_doc["source_section"],
                "text": text,
                "sha256": sha,
            }
        )

    payload_obj = {
        "schema_version": 1,
        "publisher_id": publisher_id,
        "collection_id": override_collection_id or content["collection_id"],
        "version": override_version if override_version is not None else content["version"],
        "key_id": key_id,
        "title": content["title"],
        "issued_at": issued_at,
        "expires_at": expires_at,
        "access": override_access or content["access"],
        "documents": docs,
    }
    payload_bytes = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = bytearray(private_key.sign(SIGNING_DOMAIN + payload_bytes))

    if bad_signature:
        signature[0] ^= 0xFF

    if tamper_text:
        payload_obj["documents"][-1]["text"] += " [TAMPERED]"
        payload_bytes = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    envelope = {
        "format": FORMAT_ID,
        "key_id": key_id,
        "payload_b64": base64.b64encode(payload_bytes).decode("ascii"),
        "signature_b64": base64.b64encode(bytes(signature)).decode("ascii"),
    }
    return (json.dumps(envelope, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def generate_demo_fixtures(
    *,
    key_path: Path = DEFAULT_KEY_PATH,
    content_dir: Path = REPO_ROOT / "demo" / "content",
    out_dir: Path = REPO_ROOT / "demo" / "signed",
    now: datetime | None = None,
) -> list[Path]:
    """Generate valid and negative .kavach fixtures into demo/signed/."""
    private_key, _ = ensure_publisher_keypair(key_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_now = now if now is not None else datetime.now(timezone.utc)

    issued = utc_now_iso(ref_now - timedelta(minutes=1))
    expires = utc_now_iso(ref_now + timedelta(days=90))

    v1 = json.loads((content_dir / "winter-public-v1.json").read_text(encoding="utf-8"))
    v2 = json.loads((content_dir / "winter-public-v2.json").read_text(encoding="utf-8"))
    rev = json.loads((content_dir / "reviewer-training-v1.json").read_text(encoding="utf-8"))

    unknown_key = Ed25519PrivateKey.generate()

    specs: dict[str, bytes] = {
        "winter-public-v1.kavach": build_signed_pack(
            v1, private_key=private_key, issued_at=issued, expires_at=expires
        ),
        "winter-public-v2.kavach": build_signed_pack(
            v2, private_key=private_key, issued_at=issued, expires_at=expires
        ),
        "reviewer-training-v1.kavach": build_signed_pack(
            rev, private_key=private_key, issued_at=issued, expires_at=expires
        ),
        "tampered-v3.kavach": build_signed_pack(
            v2, private_key=private_key, issued_at=issued, expires_at=expires,
            override_version=3, tamper_text=True,
        ),
        "bad-signature.kavach": build_signed_pack(
            v2, private_key=private_key, issued_at=issued, expires_at=expires,
            override_version=3, bad_signature=True,
        ),
        "unknown-key.kavach": build_signed_pack(
            v2, private_key=unknown_key, key_id="untrusted-key-99",
            issued_at=issued, expires_at=expires, override_version=3,
        ),
        "wrong-scope.kavach": build_signed_pack(
            v2, private_key=private_key, issued_at=issued, expires_at=expires,
            override_collection_id="other-collection", override_version=1,
        ),
        "expired.kavach": build_signed_pack(
            v2, private_key=private_key,
            issued_at=utc_now_iso(ref_now - timedelta(days=10)),
            expires_at=utc_now_iso(ref_now - timedelta(seconds=1)),
            override_version=3,
        ),
        "future-issued.kavach": build_signed_pack(
            v2, private_key=private_key,
            issued_at=utc_now_iso(ref_now + timedelta(minutes=10)),
            expires_at=expires,
            override_version=3,
        ),
        "bad-hash.kavach": build_signed_pack(
            v2, private_key=private_key, issued_at=issued, expires_at=expires,
            override_version=3, corrupt_hash=True,
        ),
        "conflict-v2.kavach": build_signed_pack(
            v1, private_key=private_key, issued_at=issued, expires_at=expires,
            override_version=2,
        ),
    }

    written: list[Path] = []
    for name, data in specs.items():
        target = out_dir / name
        target.write_bytes(data)
        written.append(target)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate signed demo TrustPack fixtures.")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "demo" / "signed")
    args = parser.parse_args()
    written = generate_demo_fixtures(out_dir=args.out_dir)
    print(f"Generated {len(written)} fixtures in {args.out_dir}")


if __name__ == "__main__":
    main()
