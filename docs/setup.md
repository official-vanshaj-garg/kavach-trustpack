# Setup Guide

> [!IMPORTANT]
> **Status:** Partially verified. The backend Python environment ([`requirements.lock`](../requirements.lock)) and the [AWS Cedar CLI](#aws-cedar-cli-setup) have verified procedures. Steps marked *pending* below are not yet documented here; follow the owning pull request or document until they are.

## Setup steps

Run every command from the repository root.

1. **Configuration.** Copy `.env.example` to `.env` (never commit `.env`), then edit values in place. Do not append duplicate keys.
2. **Backend environment.** Create a Python 3.12 virtual environment in `.venv/` (gitignored) and install the pinned lock:
   - macOS / Linux: `python3.12 -m venv .venv && .venv/bin/python -m pip install -r requirements.lock`
   - Windows: `py -3.12 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.lock`
3. **AWS Cedar CLI.** See [AWS Cedar CLI setup](#aws-cedar-cli-setup).
4. **Local AI runtime and models** *(pending)*. Ollama bound to `127.0.0.1:11434` with `gemma4:e2b` (fallback `gemma3:1b`), owned by Developer A.
5. **Frontend** *(pending)*. Node.js 22 LTS, Vite + React + TypeScript and `package-lock.json`, tracked in the frontend pull request.
6. **Local runtime data** *(pending)*. `data/` (gitignored) holds SQLite storage and the trusted publisher registry, created by the demo initialisation tooling.

## AWS Cedar CLI setup

KAVACH pins the official **cedar-policy-cli 4.16.0** release. The backend runs it as a local executable; there is no AWS account, SDK or network call at runtime. Installation needs internet once.

`scripts/install_cedar.py` downloads and extracts with the Python standard library. Its functional check imports the backend adapter and settings, so run it with the project `.venv` after step 2. It:

1. selects the release asset for this platform (Windows, macOS or Linux only; any other operating system or architecture is rejected),
2. downloads it from `github.com/cedar-policy/cedar/releases` and checks a SHA-256 pinned in the script (copied from the release's `sha256.sum`) **before** opening the archive,
3. extracts only the `cedar`/`cedar.exe` member, as bytes, into a temporary candidate next to the destination,
4. functionally verifies the candidate (exact version output with exit 0 and empty stderr, strict policy validation, a real ALLOW and DENY), and
5. only then atomically replaces the destination. If any step fails it prints `ERROR:`, exits 1 and leaves an existing installation unchanged.

| Platform | Release asset | Installed path |
| --- | --- | --- |
| macOS Apple silicon | `cedar-policy-cli-aarch64-apple-darwin.tar.xz` | `tools/cedar/cedar` |
| macOS Intel | `cedar-policy-cli-x86_64-apple-darwin.tar.xz` | `tools/cedar/cedar` |
| Windows x64 | `cedar-policy-cli-x86_64-pc-windows-msvc.zip` | `tools/cedar/cedar.exe` |
| Linux x64 / arm64 | `cedar-policy-cli-{x86_64,aarch64}-unknown-linux-gnu.tar.xz` | `tools/cedar/cedar` |

Verified so far: macOS arm64 (Developer B, this script revision). Windows x64 was independently verified with the previous script revision in the PR #10 review; this revision still needs a Windows run. The Intel macOS and Linux assets are pinned, but their execution has not been tested.

### Install

macOS / Linux:

```bash
.venv/bin/python scripts/install_cedar.py
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe scripts\install_cedar.py
```

Expected output ends with:

```text
version:    cedar-policy-cli 4.16.0
validate:   policy set validation passed (strict, --deny-warnings)
authorize:  reviewer ImportPack -> ALLOW ('workspace-reviewer',)
authorize:  reader   ImportPack -> DENY ()
Installed .../tools/cedar/cedar

OK. KAVACH_CEDAR_BIN=./tools/cedar/cedar
```

Then set that value in `.env`, replacing the existing `KAVACH_CEDAR_BIN=cedar` line rather than appending a second one:

```text
KAVACH_CEDAR_BIN=./tools/cedar/cedar        # macOS / Linux
KAVACH_CEDAR_BIN=./tools/cedar/cedar.exe    # Windows
```

`KAVACH_CEDAR_BIN` may be a bare name looked up on `PATH` (default `cedar`) or a path. Relative paths resolve from the repository root; `/` works as a separator on Windows too. The adapter never takes the executable or flags from a request.

### Provenance versus functional verification

| Mode | Archive checksum | Executes existing binary | Use it for |
| --- | --- | --- | --- |
| default (target absent) | yes | no (verifies the new candidate) | first install |
| default (target present) | no | **no**, refuses and exits 1 | protects against running an unknown binary |
| `--force` | yes | no (verifies the new candidate) | restore a checksum-verified copy when provenance is uncertain |
| `--verify` | no | yes | offline functional check of an executable you already trust |

Release policy:

1. The release environment must use a binary freshly installed by this script (default or `--force`), or one previously installed this way and not modified since.
2. `--verify` proves behaviour only: version, policy validation and real decisions. It does **not** prove where the executable came from.
3. If you are unsure how `tools/cedar/` was populated, run `--force` instead of `--verify`.
4. Never run an unknown executable to decide whether it is trustworthy.

### Cedar tests

The real Cedar tests fail rather than skip when no binary is found. They locate it through `KAVACH_CEDAR_BIN`, `tools/cedar/cedar(.exe)` or `PATH`.

macOS / Linux:

```bash
.venv/bin/python -m pytest backend/tests/integration/test_cedar.py backend/tests/integration/test_install_cedar.py -q
```

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/integration/test_cedar.py backend/tests/integration/test_install_cedar.py -q
```

### Manual alternative

Download the asset for your platform from the [4.16.0 release](https://github.com/cedar-policy/cedar/releases/tag/cedar-policy-cli-v4.16.0). Compare `shasum -a 256 <asset>` (macOS/Linux) or `Get-FileHash <asset> -Algorithm SHA256` (Windows) with the release's `sha256.sum`. Copy only the `cedar`/`cedar.exe` binary into `tools/cedar/`, then run the script with `--verify`.
