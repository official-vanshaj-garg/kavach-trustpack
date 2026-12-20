"""Install and verify the pinned official Cedar CLI for KAVACH (setup-time only).

Downloads the official cedar-policy-cli 4.16.0 release asset for this platform
from GitHub, checks it against the SHA-256 pinned below (copied from the
release's sha256.sum) and extracts only the `cedar` executable. The extracted
binary is first written as a temporary candidate next to the destination and
functionally verified there. Only a verified candidate replaces the target
(atomically). Runtime never downloads anything.

    python scripts/install_cedar.py            # install when the target is absent
    python scripts/install_cedar.py --force    # replace with a fresh checksum-verified copy
    python scripts/install_cedar.py --verify   # functional check of a TRUSTED existing install

Provenance: only a fresh install (default or --force) proves the binary came
from the pinned official archive. --verify runs the existing executable and
proves behaviour only (exact version, strict policy validation, a real ALLOW
and DENY through backend.app.services.cedar). It does not prove origin, so use
it only on an executable you installed with this script or otherwise trust.
The default mode refuses to execute an existing binary it did not just verify.

Functional verification imports the backend adapter and settings, so run this
with the project virtual environment after installing requirements.lock.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import lzma
import os
import platform
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

CEDAR_VERSION = "4.16.0"
RELEASE_URL = f"https://github.com/cedar-policy/cedar/releases/download/cedar-policy-cli-v{CEDAR_VERSION}/"
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_BINARY_BYTES = 128 * 1024 * 1024
VERSION_TIMEOUT_SECONDS = 10
# Exact `cedar --version` stdout observed for 4.16.0 (Rust println!, LF).
EXPECTED_VERSION_STDOUT = f"cedar-policy-cli {CEDAR_VERSION}\n".encode()

# (system, machine) -> (asset, sha256) from the official sha256.sum.
ASSETS = {
    ("darwin", "arm64"): (
        "cedar-policy-cli-aarch64-apple-darwin.tar.xz",
        "737df97741cffecf6cdddca993ce1bd05eec270fad6d98ec19501b88ac531fd8",
    ),
    ("darwin", "x86_64"): (
        "cedar-policy-cli-x86_64-apple-darwin.tar.xz",
        "5ebcb4e371973ae16e86294bb49b396753a80b4961c3295381500ad9ea100045",
    ),
    ("win32", "x86_64"): (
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
_MACHINES = {
    "darwin": {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64", "amd64": "x86_64"},
    "win32": {"amd64": "x86_64", "x86_64": "x86_64", "x64": "x86_64"},
    "linux": {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"},
}


class InstallError(Exception):
    pass


def binary_name(system: str | None = None) -> str:
    return "cedar.exe" if (system or sys.platform) == "win32" else "cedar"


def default_dest() -> Path:
    return REPO_ROOT / "tools" / "cedar" / binary_name()


def _system(sys_platform: str) -> str:
    if sys_platform == "win32":
        return "win32"
    if sys_platform == "darwin":
        return "darwin"
    if sys_platform == "linux" or sys_platform.startswith("linux"):
        return "linux"
    raise InstallError(f"Unsupported operating system {sys_platform!r}; Cedar {CEDAR_VERSION} is pinned for Windows, macOS and Linux only.")


def select_asset(sys_platform: str | None = None, machine: str | None = None) -> tuple[str, str]:
    system = _system(sys_platform if sys_platform is not None else sys.platform)
    raw = (machine if machine is not None else platform.machine()).lower()
    arch = _MACHINES[system].get(raw)
    if arch is None or (system, arch) not in ASSETS:
        raise InstallError(f"No pinned Cedar {CEDAR_VERSION} asset for {system}/{raw}.")
    return ASSETS[(system, arch)]


def download(asset: str) -> bytes:
    try:
        with urllib.request.urlopen(RELEASE_URL + asset, timeout=60) as resp:  # noqa: S310 (fixed https URL)
            data = resp.read(MAX_ARCHIVE_BYTES + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise InstallError(f"Download failed ({exc.__class__.__name__}); check connectivity and retry.") from exc
    if len(data) > MAX_ARCHIVE_BYTES:
        raise InstallError("Downloaded archive exceeds the size limit.")
    return data


def check_sha256(data: bytes, expected: str) -> None:
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise InstallError(f"SHA-256 mismatch: expected {expected}, got {actual}.")


def extract_binary(data: bytes, asset: str) -> bytes:
    """Return the bytes of the single `cedar` executable; never write archive paths."""
    wanted = binary_name("win32" if asset.endswith(".zip") else "posix")
    try:
        if asset.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                members = [m for m in zf.infolist() if not m.is_dir() and Path(m.filename).name == wanted]
                if len(members) != 1:
                    raise InstallError(f"Expected exactly one {wanted} in the archive.")
                if members[0].file_size > MAX_BINARY_BYTES:
                    raise InstallError("Archived executable exceeds the size limit.")
                with zf.open(members[0]) as handle:
                    binary = handle.read(MAX_BINARY_BYTES + 1)
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tf:
                members = [m for m in tf.getmembers() if m.isfile() and Path(m.name).name == wanted]
                if len(members) != 1:
                    raise InstallError(f"Expected exactly one {wanted} in the archive.")
                if members[0].size > MAX_BINARY_BYTES:
                    raise InstallError("Archived executable exceeds the size limit.")
                handle = tf.extractfile(members[0])
                if handle is None:
                    raise InstallError("Could not read the cedar binary from the archive.")
                binary = handle.read(MAX_BINARY_BYTES + 1)
    except (zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError, EOFError, OSError) as exc:
        raise InstallError(f"Archive could not be read ({exc.__class__.__name__}).") from exc
    if len(binary) > MAX_BINARY_BYTES:
        raise InstallError("Archived executable exceeds the size limit.")
    return binary


def check_version(path: Path) -> None:
    """Require exit 0, empty stderr and the exact expected version line."""
    try:
        proc = subprocess.run(
            [str(path), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=VERSION_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise InstallError("Cedar --version timed out.") from exc
    except OSError as exc:
        raise InstallError(f"Cedar could not be executed ({exc.__class__.__name__}).") from exc
    if proc.returncode != 0:
        raise InstallError(f"Cedar --version exited with status {proc.returncode}.")
    if proc.stderr:
        raise InstallError("Cedar --version wrote to stderr.")
    try:
        proc.stdout.decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise InstallError("Cedar --version output is not valid UTF-8.") from exc
    if proc.stdout != EXPECTED_VERSION_STDOUT:
        raise InstallError(f"Unexpected Cedar version output: {proc.stdout!r}.")


def verify(path: Path) -> None:
    """Functional verification only: version, strict validation, real ALLOW and DENY."""
    from backend.app.config import Settings
    from backend.app.services.cedar import (
        Action,
        CedarAuthorizer,
        CedarError,
        CedarUser,
        CedarWorkspace,
    )

    if not (path.is_file() and os.access(path, os.X_OK)):
        raise InstallError(f"Cedar executable not found at {path}.")
    check_version(path)
    print(f"version:    cedar-policy-cli {CEDAR_VERSION}")

    settings = Settings(_env_file=None)
    authz = CedarAuthorizer(str(path), settings.policy_path, settings.schema_path)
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


def install(dest: Path) -> None:
    """Download, checksum, extract, verify a candidate, then atomically replace dest."""
    asset, expected = select_asset()
    print(f"Downloading {asset} (cedar-policy-cli {CEDAR_VERSION}) ...")
    data = download(asset)
    check_sha256(data, expected)
    print(f"SHA-256 verified: {expected}")
    binary = extract_binary(data, asset)

    candidate: str | None = None
    try:
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Windows needs the .exe suffix to execute the candidate.
            fd, candidate = tempfile.mkstemp(dir=dest.parent, prefix=".cedar-candidate-", suffix=Path(dest).suffix)
            with os.fdopen(fd, "wb") as f:
                f.write(binary)
            os.chmod(candidate, os.stat(candidate).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError as exc:
            raise InstallError(f"Could not write the candidate executable ({exc.__class__.__name__}).") from exc

        try:
            verify(Path(candidate))
        except InstallError as exc:
            raise InstallError(f"{exc} Candidate rejected; existing installation (if any) is unchanged.") from exc

        try:
            os.replace(candidate, dest)
        except OSError as exc:
            raise InstallError(
                f"Verified candidate could not replace {dest} ({exc.__class__.__name__}); existing installation is unchanged."
            ) from exc
        candidate = None
    finally:
        if candidate is not None and os.path.exists(candidate):
            os.unlink(candidate)
    print(f"Installed {dest}")


def kavach_setting(dest: Path) -> str:
    return f"./{dest.relative_to(REPO_ROOT).as_posix()}" if dest.is_relative_to(REPO_ROOT) else str(dest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="functional check of a trusted existing install (no provenance)")
    mode.add_argument("--force", action="store_true", help="replace with a fresh checksum-verified install")
    parser.add_argument("--dest", type=Path, default=default_dest(), help="target executable path")
    args = parser.parse_args(argv)
    dest = args.dest.resolve()
    try:
        if args.verify:
            print("Functional verification only: this does not prove where the executable came from.")
            verify(dest)
        elif dest.exists() and not args.force:
            raise InstallError(
                f"{dest} already exists and was not executed. Use --verify if you installed it with this "
                "script (or otherwise trust it), or --force to replace it with a checksum-verified copy."
            )
        else:
            install(dest)
    except InstallError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"\nOK. KAVACH_CEDAR_BIN={kavach_setting(dest)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
