<h1 align="center">
  <img src="docs/assets/kavach.svg" width="100%" alt="KAVACH · Field Companion">
</h1>

<p align="center">
  <strong>When connectivity disappears, trust shouldn’t.</strong><br>
  Offline winter preparedness · <a href="https://www.wemakedevs.org/aws/winter">AWS Winter Hacks 2026</a>
</p>
<p align="center">
  <a href="#aws-cedar"><img src="docs/assets/cedar.svg" alt="AWS Cedar 4.16.0"></a>
  <a href="https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377"><img src="docs/assets/candidate.svg" alt="CI passed for b2e1eaf"></a>
</p>
<p align="center">
  <a href="#field-companion">Tour</a> ·
  <a href="#aws-cedar">Cedar</a> ·
  <a href="#verification">Evidence</a> ·
  <a href="#quick-start">Setup</a> ·
  <a href="#judging-guide">Judging</a>
</p>

**Two winter checklists. Only one mentions a spare torch battery. Which one is current?** Imagine serving far from home, packing before dawn. There’s no signal to call and ask.

A knowledge custodian installs a **TrustPack**, a signed winter guide, on one laptop. KAVACH checks its publisher and version. Readers can search the current guide and trace each passage to its source. **AWS Cedar decides who can read or update the guide, even offline.**

<p align="center">
  <a href="docs/assets/home.png"><img src="docs/assets/home.png" width="76%" alt="BAAZ opens the winter guide and Knowledge Watch on the desktop Home screen"></a>
  <a href="docs/assets/receipt-phone.png"><img src="docs/assets/receipt-phone.png" width="20%" alt="Phone-width Evidence Receipt showing citation C1, the clothing excerpt, source and exact character range"></a>
  <br>
  <em>Home and an Evidence Receipt in Chrome · Desktop and phone-width views of <a href="https://github.com/official-vanshaj-garg/kavach-trustpack/commit/b2e1eaf184e33e6c957e30b0de65441192cdf4c6">b2e1eaf</a></em>
</p>

## Field Companion

**Try the [walkthrough](docs/demo.md#recording-plan).** Install v1, then v2. Only the fictional checklist gains a spare battery. The public guidance stays the same.

| In the app | What you can do |
| --- | --- |
| **Signed TrustPacks** | Check Ed25519 signatures and SHA-256 hashes. Block altered or older editions. |
| **Knowledge Watch** | Mark a version reviewed. See when that edition is no longer available to you. |
| **My Readiness** | Pack against the current signed checklist, track progress and reset it. |
| **Find Guidance** | Search for `spare torch battery`. Inspect the authorized passage and its exact character range. |
| **[TrustLens](docs/assets/trustlens.png)** | Check local services, inspect the publisher and follow a citation back to its document. |
| **Pocket Notes** | Link a reminder to a passage. Reopening it checks access and version again. |

## AWS Cedar

Can a reader replace a guide while offline? **Cedar denies the import before FastAPI reads the file.** We chose AWS’s [open-source Cedar CLI](https://github.com/cedar-policy/cedar) so decisions stay on the laptop without a cloud connection or AWS account. FastAPI evaluates the [policy](backend/policies/policy.cedar) using the authenticated session and current package state. Cedar errors block access.

- **Reader** · Read and search current, valid public guides.
- **Knowledge custodian** (`reviewer`) · Also read restricted training material, install updates and inspect audit history.

```mermaid
flowchart LR
    UI["React<br/>browser"] --> API["FastAPI<br/>local authentication"]
    API --> C{"AWS Cedar"}
    C -->|Import| V["Verify signed<br/>TrustPack"]
    V --> DB[("SQLite<br/>FTS5")]
    C -->|Query| DB
    DB --> R["Cited retrieval<br/>Recheck access"]
    R -->|Exact excerpts| UI
    classDef navy fill:#101c2e,stroke:#91b9df,color:#fff
    classDef ice fill:#e2f0fc,stroke:#356692,color:#101c2e
    class UI,C navy
    class API,V,DB,R ice
```

## Verification

[Candidate b2e1eaf](https://github.com/official-vanshaj-garg/kavach-trustpack/tree/b2e1eaf184e33e6c957e30b0de65441192cdf4c6) passed **432 backend tests** and **47 frontend tests**. Its [GitHub Actions run](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377) passed both jobs.

On the Windows recording laptop, Wi-Fi and Ethernet stayed disconnected through startup, signed imports, search and restart. Chrome recorded **82 loopback requests and zero external page requests**. See the [test evidence and limits](docs/candidate-evidence.md).

## Quick start

Start in a fresh checkout with [Python 3.12](docs/demo.md#before-setup) and internet access for setup. Choose one frontend path.

- **Without npm** · Use the [matching source and prebuilt ZIP](docs/demo.md#prebuilt-frontend). Download `frontend-dist` from the [candidate run](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377) and extract into `frontend/dist/`.
- **With Node.js 22** · In `frontend/`, run `npm ci` then `npm run build`. Return to the repository root.

Run these commands from the repository root. Choose distinct local passwords when prompted.

<details>
<summary><strong>Windows · PowerShell</strong></summary>

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.lock
& $py scripts\install_cedar.py
$env:KAVACH_CEDAR_BIN = '.\tools\cedar\cedar.exe'
& $py -m scripts.init_demo
& $py -m scripts.make_fixtures
& $py -m uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

</details>

<details>
<summary><strong>macOS · Terminal</strong></summary>

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python scripts/install_cedar.py
export KAVACH_CEDAR_BIN=./tools/cedar/cedar
python -m scripts.init_demo
python -m scripts.make_fixtures
python -m uvicorn backend.app.main:create_production_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

</details>

Open `http://127.0.0.1:8000`. As `demo-reviewer`, open **Manage Updates** and import `demo/signed/winter-public-v2.kavach`. Sign out and search for `spare torch battery` as `demo-reader`. [Full walkthrough and troubleshooting](docs/demo.md).

## Judging guide

| [Winter Hacks criterion](https://www.wemakedevs.org/aws/winter) | What to look for |
| --- | --- |
| Idea and impact | Settle conflicting winter checklists without a signal. |
| Built on AWS | Compare Cedar’s decisions for the same import under two roles. |
| Design and usability | Go from a winter shortcut to a signed source in a narrow browser. |
| Execution | Reject a tampered update, restart and recover the current guide. |
| Demo video | [Recording plan](docs/demo.md#recording-plan) for the offline handoff and Cedar decision. |

## Scope and credits

KAVACH runs in a browser on one device. It has no native smartphone app or official defence endorsement. The [Indian Air Force iDEX challenge](https://idex.gov.in//challenges-cpt/241) inspired the project. Search is source-only and returns exact excerpts without generating answers. Notes and checklist progress last one session. Signatures verify provenance and integrity. They cannot guarantee factual accuracy. Trust depends on the laptop and signing key staying secure.

The [demo corpus](demo/content/winter-public-v2.json) paraphrases [India Meteorological Department guidance](https://mausam.imd.gov.in/mumbai/mcdata/eng_cwave.pdf) and the [National Centre for Disease Control’s Ladakh plan](https://ncdc.mohfw.gov.in/uploads/pdf/state35.pdf#page=162). Profiles and training examples are fictional.

GitHub Copilot, ChatGPT, Codex and Antigravity assisted development and review. The application runs independently of them.

[Architecture history](docs/architecture.md) · [Contracts](docs/contracts.md) · [Security limits](docs/demo.md#trust-boundaries) · [MIT](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

<h2 align="center">Three builders</h2>

<p align="center">
  <a href="https://www.linkedin.com/in/vanshajgargg"><strong>Vanshaj</strong></a> &nbsp; · &nbsp;
  <a href="https://www.linkedin.com/in/jaineesh-patel-6471902a7/"><strong>Jaineesh Patel</strong></a> &nbsp; · &nbsp;
  <a href="https://www.linkedin.com/in/nishit-patell/"><strong>Nishit Patel</strong></a>
</p>

<p align="center"><strong>Jai Hind!</strong></p>
