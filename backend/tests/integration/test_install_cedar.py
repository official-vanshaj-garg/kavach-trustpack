"""Installer tests: no network. Real Cedar is used only for the success paths."""

import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
import tarfile
import urllib.error
import zipfile

import pytest

from backend.app.config import REPO_ROOT

_spec = importlib.util.spec_from_file_location("install_cedar", REPO_ROOT / "scripts" / "install_cedar.py")
ic = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ic)

OK_VERSION = b"cedar-policy-cli 4.16.0\n"


def _real_cedar() -> str:
    for c in (
        os.environ.get("KAVACH_CEDAR_BIN"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar.exe"),
        shutil.which("cedar"),
    ):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    pytest.fail("Real Cedar CLI not found: run scripts/install_cedar.py or set KAVACH_CEDAR_BIN.")


def _tar_xz(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


# --- SETUP-R04: platform selection -------------------------------------------------


@pytest.mark.parametrize(
    "sys_platform,machine,asset",
    [
        ("win32", "AMD64", "cedar-policy-cli-x86_64-pc-windows-msvc.zip"),
        ("win32", "x86_64", "cedar-policy-cli-x86_64-pc-windows-msvc.zip"),
        ("win32", "x64", "cedar-policy-cli-x86_64-pc-windows-msvc.zip"),
        ("darwin", "arm64", "cedar-policy-cli-aarch64-apple-darwin.tar.xz"),
        ("darwin", "x86_64", "cedar-policy-cli-x86_64-apple-darwin.tar.xz"),
        ("linux", "aarch64", "cedar-policy-cli-aarch64-unknown-linux-gnu.tar.xz"),
        ("linux", "arm64", "cedar-policy-cli-aarch64-unknown-linux-gnu.tar.xz"),
        ("linux", "x86_64", "cedar-policy-cli-x86_64-unknown-linux-gnu.tar.xz"),
    ],
)
def test_supported_platforms_select_pinned_asset(sys_platform, machine, asset):
    assert ic.select_asset(sys_platform, machine)[0] == asset


@pytest.mark.parametrize(
    "sys_platform,machine,reason",
    [
        ("freebsd14", "x86_64", "Unsupported operating system"),
        ("sunos5", "x86_64", "Unsupported operating system"),
        ("cygwin", "x86_64", "Unsupported operating system"),
        ("win32", "ARM64", "No pinned"),
        ("linux", "riscv64", "No pinned"),
    ],
)
def test_unsupported_platforms_are_rejected(sys_platform, machine, reason):
    with pytest.raises(ic.InstallError, match=reason):
        ic.select_asset(sys_platform, machine)


def test_pinned_checksums_are_well_formed():
    for asset, digest in ic.ASSETS.values():
        assert asset.startswith("cedar-policy-cli-") and len(digest) == 64
        int(digest, 16)


# --- SETUP-R01: version result must be fully consistent ----------------------------


@pytest.fixture
def fake_version(monkeypatch):
    def install(stdout=OK_VERSION, stderr=b"", returncode=0, exc=None):
        def run(argv, **kwargs):
            assert argv[1:] == ["--version"] and kwargs["shell"] is False and kwargs["timeout"]
            if exc is not None:
                raise exc
            return subprocess.CompletedProcess(argv, returncode, stdout, stderr)

        monkeypatch.setattr(ic.subprocess, "run", run)

    return install


def test_exact_version_result_is_accepted(fake_version, tmp_path):
    fake_version()
    ic.check_version(tmp_path / "cedar")


@pytest.mark.parametrize(
    "kwargs,reason",
    [
        (dict(returncode=1), "exited with status 1"),
        (dict(stderr=b"warning: something\n"), "stderr"),
        (dict(stdout=b"cedar-policy-cli 4.15.0\n"), "Unexpected Cedar version"),
        (dict(stdout=b"cedar-policy-cli 4.16.0\nextra\n"), "Unexpected Cedar version"),
        (dict(stdout=b"cedar-policy-cli 4.16.0"), "Unexpected Cedar version"),
        (dict(stdout=b"\xffcedar-policy-cli 4.16.0\n"), "UTF-8"),
        (dict(stdout=b""), "Unexpected Cedar version"),
        (dict(exc=subprocess.TimeoutExpired(["cedar"], 10)), "timed out"),
        (dict(exc=PermissionError("denied")), "could not be executed"),
        (dict(exc=FileNotFoundError("missing")), "could not be executed"),
    ],
)
def test_contradictory_or_failed_version_results_are_rejected(fake_version, tmp_path, kwargs, reason):
    fake_version(**kwargs)
    with pytest.raises(ic.InstallError, match=reason):
        ic.check_version(tmp_path / "cedar")


def test_version_failure_stops_before_policy_checks(fake_version, tmp_path, monkeypatch):
    exe = tmp_path / "cedar"
    exe.write_bytes(b"x")
    exe.chmod(0o755)
    fake_version(returncode=1)

    def must_not_run(*a, **k):
        raise AssertionError("adapter must not run after a failed version check")

    import backend.app.services.cedar as cedar_module

    monkeypatch.setattr(cedar_module.CedarAuthorizer, "validate", must_not_run)
    with pytest.raises(ic.InstallError, match="exited with status 1"):
        ic.verify(exe)


# --- SETUP-R03: controlled download and archive failures ----------------------------


@pytest.mark.parametrize("exc", [urllib.error.URLError("offline"), TimeoutError("slow"), ConnectionResetError("reset")])
def test_network_failures_are_controlled(monkeypatch, exc):
    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(ic.urllib.request, "urlopen", boom)
    with pytest.raises(ic.InstallError, match="Download failed"):
        ic.download("asset")


def test_oversized_download_is_rejected(monkeypatch):
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(ic, "MAX_ARCHIVE_BYTES", 8)
    monkeypatch.setattr(ic.urllib.request, "urlopen", lambda *a, **k: Resp(b"x" * 9))
    with pytest.raises(ic.InstallError, match="size limit"):
        ic.download("asset")


@pytest.mark.parametrize(
    "asset,data,reason",
    [
        ("x.zip", b"not a zip", "Archive could not be read"),
        ("x.tar.xz", b"not an xz", "Archive could not be read"),
        ("x.tar.xz", _tar_xz({"pkg/README.md": b"r"}), "exactly one cedar"),
        ("x.tar.xz", _tar_xz({"a/cedar": b"1", "b/cedar": b"2"}), "exactly one cedar"),
        ("x.zip", _zip({"pkg/README.md": b"r"}), r"exactly one cedar\.exe"),
    ],
)
def test_bad_archives_are_controlled(asset, data, reason):
    with pytest.raises(ic.InstallError, match=reason):
        ic.extract_binary(data, asset)


def test_oversized_member_is_rejected(monkeypatch):
    monkeypatch.setattr(ic, "MAX_BINARY_BYTES", 4)
    with pytest.raises(ic.InstallError, match="size limit"):
        ic.extract_binary(_tar_xz({"pkg/cedar": b"12345"}), "x.tar.xz")
    with pytest.raises(ic.InstallError, match="size limit"):
        ic.extract_binary(_zip({"pkg/cedar.exe": b"12345"}), "x.zip")


def test_only_the_named_member_bytes_are_returned():
    assert ic.extract_binary(_tar_xz({"pkg/README.md": b"r", "pkg/cedar": b"BIN"}), "x.tar.xz") == b"BIN"
    assert ic.extract_binary(_zip({"../../evil/cedar.exe": b"EXE"}), "x.zip") == b"EXE"


# --- SETUP-R03: candidate is verified before it replaces anything -------------------


@pytest.fixture
def offline_release(monkeypatch):
    archive = _tar_xz({"pkg/cedar": b"NEW-BINARY"})
    monkeypatch.setattr(ic, "select_asset", lambda: ("x.tar.xz", hashlib.sha256(archive).hexdigest()))
    monkeypatch.setattr(ic, "download", lambda asset: archive)
    monkeypatch.setattr(ic, "binary_name", lambda system=None: "cedar")


def _leftovers(directory):
    return [p.name for p in directory.iterdir() if p.name.startswith(".cedar-candidate-")]


def test_failed_candidate_verification_keeps_existing_install(offline_release, monkeypatch, tmp_path):
    dest = tmp_path / "cedar"
    dest.write_bytes(b"OLD-BINARY")

    def reject(path):
        assert path != dest and path.read_bytes() == b"NEW-BINARY"
        raise ic.InstallError("Cedar --version timed out.")

    monkeypatch.setattr(ic, "verify", reject)
    with pytest.raises(ic.InstallError, match="existing installation \\(if any\\) is unchanged"):
        ic.install(dest)
    assert dest.read_bytes() == b"OLD-BINARY"
    assert _leftovers(tmp_path) == []


def test_fresh_install_without_verification_leaves_nothing(offline_release, monkeypatch, tmp_path):
    monkeypatch.setattr(ic, "verify", lambda path: (_ for _ in ()).throw(ic.InstallError("bad.")))
    dest = tmp_path / "sub" / "cedar"
    with pytest.raises(ic.InstallError):
        ic.install(dest)
    assert not dest.exists() and _leftovers(dest.parent) == []


def test_replace_failure_is_controlled_and_preserves_existing(offline_release, monkeypatch, tmp_path):
    dest = tmp_path / "cedar"
    dest.write_bytes(b"OLD-BINARY")
    monkeypatch.setattr(ic, "verify", lambda path: None)

    def deny(*a, **k):
        raise PermissionError("locked")

    monkeypatch.setattr(ic.os, "replace", deny)
    with pytest.raises(ic.InstallError, match="could not replace"):
        ic.install(dest)
    assert dest.read_bytes() == b"OLD-BINARY"
    assert _leftovers(tmp_path) == []


def test_write_failure_is_controlled(offline_release, monkeypatch, tmp_path):
    def deny(*a, **k):
        raise PermissionError("read-only")

    monkeypatch.setattr(ic.tempfile, "mkstemp", deny)
    with pytest.raises(ic.InstallError, match="Could not write the candidate"):
        ic.install(tmp_path / "cedar")


def test_verified_candidate_replaces_destination(offline_release, monkeypatch, tmp_path):
    dest = tmp_path / "cedar"
    dest.write_bytes(b"OLD-BINARY")
    monkeypatch.setattr(ic, "verify", lambda path: None)
    ic.install(dest)
    assert dest.read_bytes() == b"NEW-BINARY"
    assert os.access(dest, os.X_OK)
    assert _leftovers(tmp_path) == []


# --- SETUP-R02: modes ---------------------------------------------------------------


def test_default_mode_never_executes_an_existing_binary(monkeypatch, tmp_path, capsys):
    dest = tmp_path / "cedar"
    dest.write_bytes(b"UNKNOWN")
    monkeypatch.setattr(ic, "verify", lambda path: pytest.fail("must not execute existing binary"))
    monkeypatch.setattr(ic, "install", lambda path: pytest.fail("must not reinstall without --force"))
    assert ic.main(["--dest", str(dest)]) == 1
    err = capsys.readouterr().err
    assert "was not executed" in err and "--force" in err and "--verify" in err


def test_verify_and_force_are_mutually_exclusive(tmp_path):
    with pytest.raises(SystemExit):
        ic.main(["--verify", "--force", "--dest", str(tmp_path / "cedar")])


def test_main_reports_controlled_failure(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ic, "install", lambda path: (_ for _ in ()).throw(ic.InstallError("Download failed (URLError).")))
    assert ic.main(["--dest", str(tmp_path / "cedar")]) == 1
    assert capsys.readouterr().err.startswith("ERROR: Download failed")


def test_real_verify_of_trusted_install(capsys):
    assert ic.main(["--verify", "--dest", _real_cedar()]) == 0
    out = capsys.readouterr().out
    assert "does not prove where the executable came from" in out
    assert "reader   ImportPack -> DENY ()" in out


def test_real_candidate_is_verified_before_install(monkeypatch, tmp_path):
    real = _real_cedar()
    name = os.path.basename(real)
    payload = open(real, "rb").read()
    archive = _zip({f"pkg/{name}": payload}) if name.endswith(".exe") else _tar_xz({f"pkg/{name}": payload})
    asset = "x.zip" if name.endswith(".exe") else "x.tar.xz"
    monkeypatch.setattr(ic, "select_asset", lambda: (asset, hashlib.sha256(archive).hexdigest()))
    monkeypatch.setattr(ic, "download", lambda a: archive)
    dest = tmp_path / "dir with space" / name
    ic.install(dest)
    assert dest.read_bytes() == payload
    assert _leftovers(dest.parent) == []
