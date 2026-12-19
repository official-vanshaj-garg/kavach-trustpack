"""Real AWS Cedar CLI adapter (docs/contracts.md §4, P3).

Every protected operation is decided by the pinned ``cedar`` binary. Any engine
failure, timeout, diagnostic or unrecognised output raises ``CedarError`` and the
caller must deny (HTTP 503 ``CEDAR_ERROR``). There is no cache and no Python
role-check fallback.

Output grammar verified against cedar-policy-cli 4.16.0 with ``-v -f plain``:
ALLOW exits 0, DENY exits 2, and evaluation errors appear as extra
``error while evaluating policy`` lines even alongside ALLOW.

Residual limitation: output is captured to private temporary files and the size
cap is enforced after the process exits, so a misbehaving engine could use disk
space before rejection. The engine is a trusted, pinned local binary.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Literal

CEDAR_TIMEOUT_SECONDS = 3.0
MAX_OUTPUT_BYTES = 65_536
WORKSPACE_ID = "local"

_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_USER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_DECISION = re.compile(
    r"\n(?P<decision>ALLOW|DENY)\n\n"
    r"(?:note: no policies applied to this request\n"
    r"|note: this decision was due to the following policies:\n"
    r"(?P<policies>(?:  [A-Za-z0-9_-]+\n)+)\n)"
)
_EXIT_FOR = {"ALLOW": 0, "DENY": 2}
# Exact `validate --deny-warnings --error-format plain` success output of 4.16.0.
_VALIDATION_OK = (
    b"policy set validation passed\n"
    b"    Diagnostic severity: advice\n"
    b"    Caused by: no errors or warnings\n"
    b"\n"
)


class CedarError(Exception):
    """Cedar could not produce a trustworthy decision. Always fail closed."""


class Action(str, Enum):
    IMPORT_PACK = "ImportPack"
    LIST_PACKS = "ListPacks"
    VIEW_AUDIT = "ViewAudit"
    VIEW_PACK = "ViewPack"
    QUERY_PACK = "QueryPack"


_WORKSPACE_ACTIONS = {Action.IMPORT_PACK, Action.LIST_PACKS, Action.VIEW_AUDIT}


@dataclass(frozen=True)
class CedarUser:
    id: str
    role: Literal["reader", "reviewer"]


@dataclass(frozen=True)
class CedarWorkspace:
    id: str = WORKSPACE_ID


@dataclass(frozen=True)
class CedarPack:
    publisher_id: str
    collection_id: str
    version: int
    access: Literal["public", "reviewer"]
    active: bool
    valid: bool

    @property
    def id(self) -> str:
        return f"{self.publisher_id}:{self.collection_id}:{self.version}"


@dataclass(frozen=True)
class Decision:
    allowed: bool
    policy_ids: tuple[str, ...]


def _uid(entity_type: str, entity_id: str) -> str:
    return f"{entity_type}::{json.dumps(entity_id)}"


def _check_inputs(principal: CedarUser, action: Action, resource: CedarWorkspace | CedarPack) -> None:
    if not isinstance(action, Action):
        raise CedarError("unknown action")
    if not (isinstance(principal, CedarUser) and isinstance(principal.id, str)
            and _USER_ID.fullmatch(principal.id) and principal.role in ("reader", "reviewer")):
        raise CedarError("invalid principal")
    if action in _WORKSPACE_ACTIONS:
        if not (isinstance(resource, CedarWorkspace) and resource.id == WORKSPACE_ID):
            raise CedarError("action requires the local workspace")
        return
    if not (
        isinstance(resource, CedarPack)
        and all(isinstance(v, str) and _IDENTIFIER.fullmatch(v)
                for v in (resource.publisher_id, resource.collection_id))
        and type(resource.version) is int and 1 <= resource.version <= 1_000_000
        and resource.access in ("public", "reviewer")
        and type(resource.active) is bool and type(resource.valid) is bool
    ):
        raise CedarError("action requires a valid pack")


def _entities(principal: CedarUser, resource: CedarWorkspace | CedarPack) -> list[dict]:
    user = {"uid": {"type": "User", "id": principal.id}, "attrs": {"role": principal.role}, "parents": []}
    if isinstance(resource, CedarPack):
        attrs = {"access": resource.access, "active": resource.active, "valid": resource.valid}
        res = {"uid": {"type": "Pack", "id": resource.id}, "attrs": attrs, "parents": []}
    else:
        res = {"uid": {"type": "Workspace", "id": resource.id}, "attrs": {}, "parents": []}
    return [user, res]


def parse_authorize_output(returncode: int, stdout: bytes, stderr: bytes) -> Decision:
    """Accept only the exact verified grammar; everything else is an error."""
    if stderr:
        raise CedarError("engine reported diagnostics")
    try:
        text = stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CedarError("engine output is not UTF-8") from exc
    match = _DECISION.fullmatch(text)
    if match is None:
        raise CedarError("unrecognised engine output")
    decision = match["decision"]
    if returncode != _EXIT_FOR[decision]:
        raise CedarError("engine exit status does not match decision")
    policies = tuple(line.strip() for line in (match["policies"] or "").splitlines())
    if decision == "ALLOW" and not policies:
        raise CedarError("allow decision without determining policies")
    return Decision(allowed=decision == "ALLOW", policy_ids=policies)


@contextmanager
def _private_workdir() -> Iterator[str]:
    """Per-call temp directory; creation, use and cleanup failures all fail closed."""
    try:
        with tempfile.TemporaryDirectory(prefix="kavach-cedar-") as workdir:
            yield workdir
    except OSError as exc:
        raise CedarError("engine workspace unavailable") from exc


class CedarAuthorizer:
    def __init__(
        self,
        cedar_bin: str,
        policy_path: Path,
        schema_path: Path,
        timeout: float = CEDAR_TIMEOUT_SECONDS,
    ) -> None:
        self._cedar_bin = cedar_bin
        self._policy_path = Path(policy_path)
        self._schema_path = Path(schema_path)
        self._timeout = timeout

    @classmethod
    def from_settings(cls, settings) -> CedarAuthorizer:
        return cls(settings.cedar_bin, settings.policy_path, settings.schema_path)

    def _executable(self) -> str:
        is_path = os.sep in self._cedar_bin or bool(os.altsep and os.altsep in self._cedar_bin)
        path = self._cedar_bin if is_path else shutil.which(self._cedar_bin)
        if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
            raise CedarError("cedar executable unavailable")
        return path

    def _run(self, args: list[str], workdir: str) -> tuple[int, bytes, bytes]:
        out_path, err_path = os.path.join(workdir, "stdout"), os.path.join(workdir, "stderr")
        try:
            with open(out_path, "wb") as out, open(err_path, "wb") as err:
                proc = subprocess.run(
                    [self._executable(), *args],
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=err,
                    timeout=self._timeout,
                    shell=False,
                    env={},
                    cwd=workdir,
                    check=False,
                )
            if os.path.getsize(out_path) > MAX_OUTPUT_BYTES or os.path.getsize(err_path) > MAX_OUTPUT_BYTES:
                raise CedarError("engine output too large")
            with open(out_path, "rb") as out, open(err_path, "rb") as err:
                return proc.returncode, out.read(), err.read()
        except subprocess.TimeoutExpired as exc:
            raise CedarError("engine timed out") from exc
        except OSError as exc:
            raise CedarError("engine could not be executed") from exc

    def validate(self) -> None:
        """Strictly validate policies against the schema; required before readiness."""
        with _private_workdir() as workdir:
            code, stdout, stderr = self._run(
                ["validate", "--schema", str(self._schema_path), "--policies", str(self._policy_path),
                 "--deny-warnings", "--error-format", "plain"],
                workdir,
            )
        if code != 0 or stderr or stdout != _VALIDATION_OK:
            raise CedarError("policy validation failed")

    def authorize(
        self, principal: CedarUser, action: Action, resource: CedarWorkspace | CedarPack
    ) -> Decision:
        _check_inputs(principal, action, resource)
        request = {
            "principal": _uid("User", principal.id),
            "action": _uid("Action", action.value),
            "resource": _uid("Pack" if isinstance(resource, CedarPack) else "Workspace", resource.id),
            "context": {},
        }
        with _private_workdir() as workdir:
            entities_path = os.path.join(workdir, "entities.json")
            request_path = os.path.join(workdir, "request.json")
            try:
                with open(entities_path, "w", encoding="utf-8") as f:
                    json.dump(_entities(principal, resource), f)
                with open(request_path, "w", encoding="utf-8") as f:
                    json.dump(request, f)
            except OSError as exc:
                raise CedarError("engine request could not be written") from exc
            code, stdout, stderr = self._run(
                ["authorize", "--schema", str(self._schema_path), "--policies", str(self._policy_path),
                 "--entities", entities_path, "--request-json", request_path,
                 "--verbose", "--error-format", "plain"],
                workdir,
            )
        return parse_authorize_output(code, stdout, stderr)
