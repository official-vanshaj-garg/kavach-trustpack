import os
import shutil
import subprocess
import sys
import tempfile

import pytest

from backend.app.config import REPO_ROOT
from backend.app.services import cedar as cedar_module
from backend.app.services.cedar import (
    Action,
    CedarAuthorizer,
    CedarError,
    CedarPack,
    CedarUser,
    CedarWorkspace,
    parse_authorize_output,
)

POLICY = REPO_ROOT / "backend" / "policies" / "policy.cedar"
SCHEMA = REPO_ROOT / "backend" / "policies" / "schema.cedarschema"

READER = CedarUser("reader-01", "reader")
REVIEWER = CedarUser("reviewer-01", "reviewer")
WS = CedarWorkspace()

VALIDATION_OK = (
    b"policy set validation passed\n    Diagnostic severity: advice\n"
    b"    Caused by: no errors or warnings\n\n"
)
ALLOW_NO_POLICY = b"\nALLOW\n\nnote: no policies applied to this request\n"
DENY_NO_POLICY = b"\nDENY\n\nnote: no policies applied to this request\n"
ALLOW_LIST = b"\nALLOW\n\nnote: this decision was due to the following policies:\n  list\n\n"


def pack(access="public", active=True, valid=True):
    return CedarPack("demo-publisher", "winter-public", 2, access, active, valid)


def _find_cedar() -> str:
    candidates = [
        os.environ.get("KAVACH_CEDAR_BIN"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar"),
        str(REPO_ROOT / "tools" / "cedar" / "cedar.exe"),
        shutil.which("cedar"),
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    pytest.fail("Real Cedar CLI not found: install it to tools/cedar/ or set KAVACH_CEDAR_BIN (no mock fallback).")


@pytest.fixture(scope="module")
def cedar_bin():
    return _find_cedar()


@pytest.fixture
def authz(cedar_bin):
    return CedarAuthorizer(cedar_bin, POLICY, SCHEMA)


@pytest.fixture
def fake_engine(monkeypatch):
    """Portable engine double injected at subprocess.run; runs nothing.

    Writes the given bytes to the adapter's real capture files so its size,
    framing, exit and stderr checks run unchanged on every OS. Uses the current
    Python interpreter as the 'binary' purely to satisfy the executable check.
    """

    def install(stdout=b"", stderr=b"", returncode=0, exc=None):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            if exc is not None:
                raise exc
            kwargs["stdout"].write(stdout)
            kwargs["stderr"].write(stderr)
            return subprocess.CompletedProcess(argv, returncode)

        monkeypatch.setattr(cedar_module.subprocess, "run", run)
        return CedarAuthorizer(sys.executable, POLICY, SCHEMA), calls

    return install


def test_repository_policies_validate_against_schema(authz):
    authz.validate()


# Blueprint §11 permission matrix plus contract §4 inactive/invalid forbids.
@pytest.mark.parametrize(
    "principal,action,resource,allowed,policy",
    [
        (REVIEWER, Action.LIST_PACKS, WS, True, "list"),
        (READER, Action.LIST_PACKS, WS, True, "list"),
        (REVIEWER, Action.IMPORT_PACK, WS, True, "workspace-reviewer"),
        (READER, Action.IMPORT_PACK, WS, False, None),
        (REVIEWER, Action.VIEW_AUDIT, WS, True, "workspace-reviewer"),
        (READER, Action.VIEW_AUDIT, WS, False, None),
        (REVIEWER, Action.VIEW_PACK, pack("public"), True, "read-current"),
        (READER, Action.VIEW_PACK, pack("public"), True, "read-current"),
        (REVIEWER, Action.VIEW_PACK, pack("reviewer"), True, "read-current"),
        (READER, Action.VIEW_PACK, pack("reviewer"), False, None),
        (REVIEWER, Action.QUERY_PACK, pack("public"), True, "read-current"),
        (READER, Action.QUERY_PACK, pack("public"), True, "read-current"),
        (REVIEWER, Action.QUERY_PACK, pack("reviewer"), True, "read-current"),
        (READER, Action.QUERY_PACK, pack("reviewer"), False, None),
        (REVIEWER, Action.VIEW_PACK, pack(active=False), False, "deny-invalid"),
        (REVIEWER, Action.QUERY_PACK, pack(valid=False), False, "deny-invalid"),
        (READER, Action.QUERY_PACK, pack(active=False, valid=False), False, "deny-invalid"),
    ],
)
def test_real_cedar_decision_matrix(authz, principal, action, resource, allowed, policy):
    decision = authz.authorize(principal, action, resource)
    assert decision.allowed is allowed
    assert decision.policy_ids == ((policy,) if policy else ())


def test_temporary_request_files_are_cleaned_up(authz, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    authz.authorize(READER, Action.IMPORT_PACK, WS)
    assert list(tmp_path.iterdir()) == []


def test_real_evaluation_error_alongside_allow_fails_closed(cedar_bin, tmp_path):
    # Cedar 4.16 prints ALLOW with exit 0 even though another policy errored.
    policy = tmp_path / "policy.cedar"
    policy.write_text(
        '@id("ok")\npermit(principal is User, action == Action::"ListPacks", resource is Workspace);\n'
        '@id("boom")\npermit(principal is User, action == Action::"ListPacks", resource is Workspace)\n'
        "when { (2147483647 * 2147483647 * 2147483647) > 0 };\n"
    )
    with pytest.raises(CedarError):
        CedarAuthorizer(cedar_bin, policy, SCHEMA).authorize(READER, Action.LIST_PACKS, WS)


def test_policy_that_fails_validation_blocks_readiness(cedar_bin, tmp_path):
    policy = tmp_path / "policy.cedar"
    policy.write_text("permit(principal, action, resource) when { principal.nope == 1 };\n")
    with pytest.raises(CedarError):
        CedarAuthorizer(cedar_bin, policy, SCHEMA).validate()


def test_unparseable_policy_fails_closed(cedar_bin, tmp_path):
    policy = tmp_path / "policy.cedar"
    policy.write_text("permit(principal")
    with pytest.raises(CedarError):
        CedarAuthorizer(cedar_bin, policy, SCHEMA).authorize(REVIEWER, Action.IMPORT_PACK, WS)


@pytest.mark.parametrize("cedar_bin_value", ["/nonexistent/cedar", "kavach-no-such-cedar-binary"])
def test_missing_binary_fails_closed(cedar_bin_value):
    authz = CedarAuthorizer(cedar_bin_value, POLICY, SCHEMA)
    with pytest.raises(CedarError, match="executable unavailable"):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    with pytest.raises(CedarError, match="executable unavailable"):
        authz.validate()


def test_real_subprocess_timeout_fails_closed(tmp_path, monkeypatch):
    # A real child that sleeps far past the adapter timeout makes the timeout
    # deterministic (a 1 ms limit on the real Cedar binary was hardware-dependent).
    real_run = subprocess.run
    started = []

    def slow_engine(argv, **kwargs):
        assert kwargs["shell"] is False and kwargs["timeout"] == 0.5
        started.append(argv[1])
        # Keep the adapter's capture files, cwd and timeout; inherit env so the
        # interpreter can start on Windows.
        kwargs["env"] = dict(os.environ)
        return real_run([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)

    monkeypatch.setattr(cedar_module.subprocess, "run", slow_engine)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    authz = CedarAuthorizer(sys.executable, POLICY, SCHEMA, timeout=0.5)
    with pytest.raises(CedarError, match="timed out"):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    with pytest.raises(CedarError, match="timed out"):
        authz.validate()
    assert started == ["authorize", "validate"]
    assert list(tmp_path.iterdir()) == []


def test_timeout_expiry_maps_to_cedar_error(fake_engine):
    authz, calls = fake_engine(exc=subprocess.TimeoutExpired(["cedar"], 3))
    with pytest.raises(CedarError, match="timed out"):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    assert len(calls) == 1


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_oversized_output_fails_closed(fake_engine, stream):
    authz, _ = fake_engine(**{stream: b"A" * 70_000})
    with pytest.raises(CedarError, match="too large"):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)


@pytest.mark.parametrize(
    "stdout,stderr,returncode,reason",
    [
        (b"ALLOW", b"", 0, "unrecognised"),  # bare substring, wrong grammar
        (b"", b"", 0, "unrecognised"),  # empty output
        (ALLOW_LIST, b"", 2, "exit status"),  # allow frame, deny exit
        (ALLOW_LIST, b"", 1, "exit status"),  # allow frame, error exit
        (ALLOW_LIST, b"warn\n", 0, "diagnostics"),  # anything on stderr
        (ALLOW_NO_POLICY, b"", 0, "without determining policies"),  # R02
        (b"\xff" + ALLOW_LIST, b"", 0, "UTF-8"),
    ],
)
def test_unexpected_engine_output_fails_closed(fake_engine, stdout, stderr, returncode, reason):
    authz, calls = fake_engine(stdout=stdout, stderr=stderr, returncode=returncode)
    with pytest.raises(CedarError, match=reason):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    assert calls and calls[0][1] == "authorize"


def test_parser_accepts_only_verified_grammar():
    assert parse_authorize_output(0, ALLOW_LIST, b"").policy_ids == ("list",)
    assert parse_authorize_output(2, DENY_NO_POLICY, b"") == cedar_module.Decision(False, ())
    forbid = b"\nDENY\n\nnote: this decision was due to the following policies:\n  deny-invalid\n\n"
    assert parse_authorize_output(2, forbid, b"").policy_ids == ("deny-invalid",)
    two = b"\nALLOW\n\nnote: this decision was due to the following policies:\n  a\n  b\n\n"
    assert parse_authorize_output(0, two, b"").policy_ids == ("a", "b")
    with_error = b"\nDENY\n\nerror while evaluating policy `list`: boom\n\nnote: no policies applied to this request\n"
    with pytest.raises(CedarError, match="unrecognised"):
        parse_authorize_output(2, with_error, b"")


def test_contradictory_allow_without_policies_is_rejected():
    # R02: an ALLOW must name at least one determining permit.
    with pytest.raises(CedarError, match="without determining policies"):
        parse_authorize_output(0, ALLOW_NO_POLICY, b"")


def test_real_multiple_determining_policies_are_all_reported(cedar_bin, tmp_path):
    policy = tmp_path / "policy.cedar"
    policy.write_text(
        '@id("first")\npermit(principal is User, action == Action::"ListPacks", resource is Workspace);\n'
        '@id("second")\npermit(principal is User, action == Action::"ListPacks", resource is Workspace);\n'
    )
    decision = CedarAuthorizer(cedar_bin, policy, SCHEMA).authorize(READER, Action.LIST_PACKS, WS)
    assert decision.allowed is True
    assert sorted(decision.policy_ids) == ["first", "second"]


def test_validation_accepts_exact_success_frame(fake_engine):
    authz, calls = fake_engine(stdout=VALIDATION_OK)
    authz.validate()
    assert calls[0][1] == "validate"


@pytest.mark.parametrize(
    "stdout,stderr,returncode",
    [
        (VALIDATION_OK + b"  \xc3\x97 policy set validation failed\n", b"", 0),  # contradictory suffix
        (VALIDATION_OK[:-1] + b"\xff\n", b"", 0),  # malformed bytes
        (b"policy set validation passed\n", b"", 0),  # truncated frame
        (VALIDATION_OK, b"", 3),  # non-zero exit
        (VALIDATION_OK, b"warning\n", 0),  # stderr present
        (b"", b"", 0),
    ],
)
def test_validation_rejects_anything_but_exact_success(fake_engine, stdout, stderr, returncode):
    authz, _ = fake_engine(stdout=stdout, stderr=stderr, returncode=returncode)
    with pytest.raises(CedarError, match="validation failed"):
        authz.validate()


_REAL_TEMPDIR = tempfile.TemporaryDirectory


class _BrokenTempDir:
    def __init__(self, fail_on):
        self.fail_on = fail_on
        self._real = None

    def __call__(self, *args, **kwargs):
        if self.fail_on == "create":
            raise PermissionError("denied")
        self._real = _REAL_TEMPDIR(*args, **kwargs)
        return self

    def __enter__(self):
        return self._real.__enter__()

    def __exit__(self, *exc):
        self._real.__exit__(*exc)
        if self.fail_on == "cleanup":
            raise PermissionError("denied")
        return False


@pytest.mark.parametrize("fail_on", ["create", "cleanup"])
def test_temp_directory_lifecycle_failures_fail_closed(authz, monkeypatch, fail_on):
    monkeypatch.setattr(cedar_module.tempfile, "TemporaryDirectory", _BrokenTempDir(fail_on))
    with pytest.raises(CedarError, match="workspace unavailable"):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    with pytest.raises(CedarError, match="workspace unavailable"):
        authz.validate()


def test_request_file_write_failure_fails_closed(fake_engine, monkeypatch):
    authz, calls = fake_engine(stdout=ALLOW_LIST)

    def deny_dump(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(cedar_module.json, "dump", deny_dump)
    with pytest.raises(CedarError, match="request could not be written"):
        authz.authorize(REVIEWER, Action.LIST_PACKS, WS)
    assert calls == []


@pytest.mark.parametrize(
    "principal,action,resource",
    [
        (CedarUser("reader-01", "admin"), Action.LIST_PACKS, WS),
        (CedarUser('x"::evil', "reviewer"), Action.LIST_PACKS, WS),
        (REVIEWER, Action.IMPORT_PACK, pack()),
        (REVIEWER, Action.VIEW_PACK, WS),
        (REVIEWER, Action.VIEW_PACK, CedarPack("demo-publisher", "winter-public", True, "public", True, True)),
        (REVIEWER, Action.VIEW_PACK, CedarPack("demo-publisher", "winter-public", 2, "secret", True, True)),
        (REVIEWER, Action.VIEW_PACK, CedarPack("demo-publisher", "winter-public", 2, "public", 1, True)),
        (REVIEWER, "ImportPack", WS),
    ],
)
def test_invalid_server_inputs_never_reach_engine(principal, action, resource):
    # A bogus executable proves rejection happens before any subprocess call.
    authz = CedarAuthorizer("/nonexistent/cedar", POLICY, SCHEMA)
    with pytest.raises(CedarError, match="invalid|requires|unknown"):
        authz.authorize(principal, action, resource)
