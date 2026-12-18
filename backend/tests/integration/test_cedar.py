import os
import shutil
import stat
from pathlib import Path

import pytest

from backend.app.config import REPO_ROOT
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


def pack(access="public", active=True, valid=True):
    return CedarPack("demo-publisher", "winter-public", 2, access, active, valid)


def _find_cedar() -> str:
    candidates = [os.environ.get("KAVACH_CEDAR_BIN"), str(REPO_ROOT / "tools" / "cedar" / "cedar"), shutil.which("cedar")]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    pytest.fail("Real Cedar CLI not found: install it to tools/cedar/cedar or set KAVACH_CEDAR_BIN (no mock fallback).")


@pytest.fixture(scope="module")
def cedar_bin():
    return _find_cedar()


@pytest.fixture
def authz(cedar_bin):
    return CedarAuthorizer(cedar_bin, POLICY, SCHEMA)


def fake_engine(tmp_path: Path, script: str) -> str:
    path = tmp_path / "fake-cedar"
    path.write_text("#!/bin/sh\n" + script + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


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
    with pytest.raises(CedarError):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)
    with pytest.raises(CedarError):
        authz.validate()


def test_timeout_fails_closed(tmp_path):
    authz = CedarAuthorizer(fake_engine(tmp_path, "sleep 5"), POLICY, SCHEMA, timeout=0.3)
    with pytest.raises(CedarError):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)


@pytest.mark.parametrize(
    "script",
    [
        "echo ALLOW",  # bare substring, wrong grammar
        "printf '\\nALLOW\\n\\nnote: no policies applied to this request\\n'; exit 2",  # exit mismatch
        "printf '\\nALLOW\\n\\nnote: no policies applied to this request\\n'; echo warn >&2",  # stderr
        "printf '\\nALLOW\\n\\nnote: no policies applied to this request\\n'; exit 1",
        "head -c 70000 /dev/zero | tr '\\0' 'A'",  # oversized output
        "exit 0",  # empty output
    ],
)
def test_unexpected_engine_output_fails_closed(tmp_path, script):
    authz = CedarAuthorizer(fake_engine(tmp_path, script), POLICY, SCHEMA)
    with pytest.raises(CedarError):
        authz.authorize(REVIEWER, Action.IMPORT_PACK, WS)


def test_parser_accepts_only_verified_grammar():
    ok = b"\nALLOW\n\nnote: this decision was due to the following policies:\n  list\n\n"
    assert parse_authorize_output(0, ok, b"").policy_ids == ("list",)
    deny = b"\nDENY\n\nnote: no policies applied to this request\n"
    assert parse_authorize_output(2, deny, b"").allowed is False
    with_error = b"\nDENY\n\nerror while evaluating policy `list`: boom\n\nnote: no policies applied to this request\n"
    with pytest.raises(CedarError):
        parse_authorize_output(2, with_error, b"")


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
