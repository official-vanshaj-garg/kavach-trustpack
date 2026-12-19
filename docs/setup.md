# Setup Guide

> [!IMPORTANT]
> **Status:** Pending environment and dependency installation.
> In Stage 1 (Repository Foundation), no dependencies, virtual environments, Vite scaffolding, Cedar binaries, Ollama runtimes, or model weights have been installed.

## Planned Future Setup Steps (Not Yet Executable)

Once the team approves the Stage 1 foundation and begins environment provisioning on feature branches, setup will cover:

1. **Configuration:**
   - Copy `.env.example` to `.env` (never commit `.env`).
2. **Backend Environment (Pending):**
   - Provision Python 3.12 virtual environment (`.venv/`, excluded by `.gitignore`).
   - Install backend and test dependencies (`FastAPI`, `Uvicorn`, `Pydantic v2`, `pydantic-settings`, `cryptography`, `argon2-cffi`, `python-multipart`, `httpx`, `pytest`, `pytest-cov`) and generate `requirements.lock` after verification.
3. **AWS Cedar CLI (verified procedure):** see [Cedar CLI setup](#aws-cedar-cli-setup) below.
4. **Local AI Runtime & Models (Pending):**
   - Install Ollama bound to `127.0.0.1:11434`.
   - Pull `gemma4:e2b` (and `gemma3:1b` as fallback).
5. **Frontend Environment (Pending):**
   - Verify Node.js 22 LTS compatibility, initialize Vite + React + TypeScript in `frontend/`, install dependencies (`lucide-react`), and commit `package-lock.json` after verification.
6. **Local Runtime Directories (Pending):**
   - Initialize `data/` (gitignored) for SQLite storage and local trusted publisher registry during runtime setup.

Detailed, verified commands will be added here only after each dependency and tool is actually installed and tested.

## AWS Cedar CLI setup

KAVACH pins the official **cedar-policy-cli 4.16.0** release. The backend runs it as a local executable; there is no AWS account, SDK or network call at runtime. Installation needs internet once.

`scripts/install_cedar.py` (standard library only) downloads the release asset for your platform from `github.com/cedar-policy/cedar/releases`, checks it against a SHA-256 pinned in the script (copied from the release's `sha256.sum`), and writes **only** the `cedar` executable into the gitignored `tools/cedar/` directory. It then verifies the install through the backend adapter.

| Platform | Release asset | Installed path |
| --- | --- | --- |
| macOS Apple silicon | `cedar-policy-cli-aarch64-apple-darwin.tar.xz` | `tools/cedar/cedar` |
| macOS Intel | `cedar-policy-cli-x86_64-apple-darwin.tar.xz` | `tools/cedar/cedar` |
| Windows x64 | `cedar-policy-cli-x86_64-pc-windows-msvc.zip` | `tools/cedar/cedar.exe` |
| Linux x64 / arm64 | `cedar-policy-cli-{x86_64,aarch64}-unknown-linux-gnu.tar.xz` | `tools/cedar/cedar` |

Run from the repository root after creating `.venv` and installing `requirements.lock`.

macOS / Linux:

```bash
.venv/bin/python scripts/install_cedar.py
echo 'KAVACH_CEDAR_BIN=./tools/cedar/cedar' >> .env
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe scripts\install_cedar.py
Add-Content .env 'KAVACH_CEDAR_BIN=./tools/cedar/cedar.exe'
```

Expected output ends with:

```text
version:    cedar-policy-cli 4.16.0
validate:   policy set validation passed (strict, --deny-warnings)
authorize:  reviewer ImportPack -> ALLOW ('workspace-reviewer',)
authorize:  reader   ImportPack -> DENY ()
```

Re-check an existing install at any time with `--verify`. A checksum mismatch, a different CLI version, a policy validation failure or an unexpected decision prints `ERROR:` and exits 1. Do not continue with a failed install, and never replace Cedar with a hardcoded role check.

`KAVACH_CEDAR_BIN` may be a bare name looked up on `PATH` (default `cedar`) or a path. Relative paths resolve from the repository root; `/` works as a separator on Windows too. The adapter never takes the executable or flags from a request.

Run the real Cedar tests (they fail rather than skip when no binary is found):

```bash
.venv/bin/python -m pytest backend/tests/integration/test_cedar.py -q
```

**Manual alternative.** Download the asset for your platform from the [4.16.0 release](https://github.com/cedar-policy/cedar/releases/tag/cedar-policy-cli-v4.16.0). Compare `shasum -a 256 <asset>` (macOS/Linux) or `Get-FileHash <asset> -Algorithm SHA256` (Windows) with the release's `sha256.sum`. Copy only the `cedar`/`cedar.exe` binary into `tools/cedar/`, then run `scripts/install_cedar.py --verify`.
