"""Install and verify the pinned official Cedar CLI for KAVACH (setup-time only).

Downloads the official cedar-policy-cli 4.16.0 release asset for this platform
from GitHub, checks it against the SHA-256 pinned below (copied from the
release's sha256.sum), and writes only the `cedar` executable to tools/cedar/.
Nothing else from the archive is extracted. Runtime never downloads anything.

    python scripts/install_cedar.py            # install if missing, then verify
    python scripts/install_cedar.py --verify   # verify an existing install only

Verification runs the real binary through the merged adapter
(backend.app.services.cedar): exact version, strict policy/schema validation,
one real ALLOW and one real DENY.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import platform
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

CEDAR_VERSION = "4.16.0"
RELEASE_URL = f"https://github.com/cedar-policy/cedar/releases/download/cedar-policy-cli-v{CEDAR_VERSION}/"
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024

# (sys.platform prefix, machine) -> (asset, sha256) from the official sha256.sum.
ASSETS = {
    ("darwin", "arm64"): (
        "cedar-policy-cli-aarch64-apple-darwin.tar.xz",
        "737df97741cffecf6cdddca993ce1bd05eec270fad6d98ec19501b88ac531fd8",
    ),
    ("darwin", "x86_64"): (
        "cedar-policy-cli-x86_64-apple-darwin.tar.xz",
        "5ebcb4e371973ae16e86294bb49b396753a80b4961c3295381500ad9ea100045",
    ),
    ("win32", "amd64"): (
        "cedar-policy-cli-x86_64-pc-windows-msvc.zip",
        "a955734410ec1a9202af8940ebdd16a83749d913fe8d68d05a24414163763223",
    ),
    ("linux", "x86_64"): (
        "cedar-policy-cli-x86_64-unknown-linux-gnu.tar.xz",
        "2b059030fabe8c1580121fe112d5cef5751a4e46f78814fa24cebfd8b5250c59",
    ),
    ("linux", "aarch64"): (
        "cedar-policy-cli-aarch64-unknown-linux-gnu.tar.xz",
        "1ee08a42b4be681650f6395175e235e9745e76cec33f3a99aa7b84edfdac0b83",
    ),
}
_MACHINE_ALIASES = {"x64": "x86_64", "amd64": "amd64", "arm64": "arm64", "aarch64": "aarch64"}


class InstallError(Exception):
    pass


def binary_name() -> str:
    return "cedar.exe" if sys.platform == "win32" else "cedar"


def default_dest() -> Path:
    return REPO_ROOT / "tools" / "cedar" / binary_name()


def select_asset() -> tuple[str, str]:
    system = "win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"
    machine = platform.machine().lower()
    machine = _MACHINE_ALIASES.get(machine, machine)
    if system == "win32" and machine == "x86_64":
        machine = "amd64"
    if system == "linux" and machine == "arm64":
        machine = "aarch64"
    try:
        return ASSETS[(system, machine)]
    except KeyError:
        raise InstallError(f"No pinned Cedar {CEDAR_VERSION} asset for {system}/{machine}.") from None


def download(asset: str) -> bytes:
    with urllib.request.urlopen(RELEASE_URL + asset, timeout=60) as resp:  # noqa: S310 (fixed https URL)
        data = resp.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES:
        raise InstallError("Downloaded archive exceeds the size limit.")
    return data


def check_sha256(data: bytes, expected: str) -> None:
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise InstallError(f"SHA-256 mismatch: expected {expected}, got {actual}.")


def extract_binary(data: bytes, asset: str) -> bytes:
    """Return the bytes of the single `cedar` executable; never write archive paths."""
    wanted = binary_name()
    if asset.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = [m for m in zf.infolist() if not m.is_dir() and Path(m.filename).name == wanted]
            if len(members) != 1:
                raise InstallError(f"Expected exactly one {wanted} in the archive.")
            return zf.read(members[0])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tf:
        members = [m for m in tf.getmembers() if m.isfile() and Path(m.name).name == wanted]
        if len(members) != 1:
            raise InstallError(f"Expected exactly one {wanted} in the archive.")
        handle = tf.extractfile(members[0])
        if handle is None:
            raise InstallError("Could not read the cedar binary from the archive.")
        return handle.read()


def install(dest: Path) -> None:
    asset, expected = select_asset()
    print(f"Downloading {asset} (cedar-policy-cli {CEDAR_VERSION}) ...")
    data = download(asset)
    check_sha256(data, expected)
    print(f"SHA-256 verified: {expected}")
    binary = extract_binary(data, asset)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".cedar-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(binary)
        os.chmod(tmp, os.stat(tmp).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"Installed {dest}")


def verify(dest: Path) -> None:
    from backend.app.config import Settings
    from backend.app.services.cedar import (
        Action,
        CedarAuthorizer,
        CedarError,
        CedarUser,
        CedarWorkspace,
    )

    if not (dest.is_file() and os.access(dest, os.X_OK)):
        raise InstallError(f"Cedar executable not found at {dest}.")
    version = subprocess.run(
        [str(dest), "--version"], capture_output=True, timeout=10, check=False, shell=False
    ).stdout.decode("utf-8", "replace").strip()
    if version != f"cedar-policy-cli {CEDAR_VERSION}":
        raise InstallError(f"Unexpected Cedar version output: {version!r}.")
    print(f"version:    {version}")

    settings = Settings(_env_file=None)
    authz = CedarAuthorizer(str(dest), settings.policy_path, settings.schema_path)
    try:
        authz.validate()
        print("validate:   policy set validation passed (strict, --deny-warnings)")
        allow = authz.authorize(CedarUser("reviewer-01", "reviewer"), Action.IMPORT_PACK, CedarWorkspace())
        deny = authz.authorize(CedarUser("reader-01", "reader"), Action.IMPORT_PACK, CedarWorkspace())
    except CedarError as exc:
        raise InstallError(f"Cedar adapter check failed: {exc}.") from exc
    if not (allow.allowed and allow.policy_ids == ("workspace-reviewer",)):
        raise InstallError(f"Expected reviewer ImportPack ALLOW, got {allow}.")
    if deny.allowed or deny.policy_ids:
        raise InstallError(f"Expected reader ImportPack DENY, got {deny}.")
    print(f"authorize:  reviewer ImportPack -> ALLOW {allow.policy_ids}")
    print("authorize:  reader   ImportPack -> DENY ()")
    setting = f"./{dest.relative_to(REPO_ROOT).as_posix()}" if dest.is_relative_to(REPO_ROOT) else str(dest)
    print(f"\nOK. Set KAVACH_CEDAR_BIN={setting} in your local .env")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true", help="only verify an existing install")
    parser.add_argument("--force", action="store_true", help="reinstall even if the binary exists")
    parser.add_argument("--dest", type=Path, default=default_dest(), help="target executable path")
    args = parser.parse_args(argv)
    dest = args.dest.resolve()
    try:
        if not args.verify and (args.force or not dest.exists()):
            install(dest)
        verify(dest)
    except InstallError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
