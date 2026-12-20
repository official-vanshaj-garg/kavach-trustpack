# Run KAVACH Field Companion

[README](../README.md#quick-start) · [Candidate test record](candidate-evidence.md) · [Recording plan](#recording-plan)

Use a fresh directory and one laptop. Complete downloads before disconnecting. The browser, FastAPI, Cedar and SQLite run locally. You do not need an AWS account, an inference server or a model download.

## Before setup

- Use Python 3.12 with SQLite FTS5. The Cedar installer supports Windows x64, macOS on Apple silicon or Intel and Linux x64 or arm64. See the [installer notes](setup.md#aws-cedar-cli-setup) for supported builds and the pinned checksum procedure.
- On Windows, check `py -3.12 -V`. If your launcher cannot find a Python 3.12 installation managed by uv, replace the first command in the README with the following two lines. The remaining commands use the virtual environment directly.

```powershell
$py312 = uv python find 3.12
& $py312 -m venv .venv
```

- On macOS, check `python3.12 -V` in Terminal. On managed devices use only permitted software and transfers. You can use the prebuilt frontend below without installing Node.js.
- Use the [Quick start](../README.md#quick-start) commands from the repository root. They set the Cedar path for the current shell. A fresh installation uses the defaults in [Settings](../backend/app/config.py). If you keep a local `.env`, edit each setting once and keep it out of Git. Avoid pointing a new installation at another demo’s database or registry.
- The first Cedar installation verifies the official CLI archive, validates the policy and checks a real reviewer allow and reader deny. For an existing trusted installation, append `--verify` to the installer command to check its behavior. Verification alone cannot establish how a binary was obtained.

## Prebuilt frontend

The [verified source](https://github.com/official-vanshaj-garg/kavach-trustpack/tree/b2e1eaf184e33e6c957e30b0de65441192cdf4c6) and [successful release-check run](https://github.com/official-vanshaj-garg/kavach-trustpack/actions/runs/50643305377) share the full commit ID below.

```text
b2e1eaf184e33e6c957e30b0de65441192cdf4c6
```

1. Use the [candidate source ZIP](https://github.com/official-vanshaj-garg/kavach-trustpack/archive/b2e1eaf184e33e6c957e30b0de65441192cdf4c6.zip) or a checkout of this revision. In a Git checkout, compare `git rev-parse HEAD` with the run’s source commit. A pull request may use a synthetic merge revision. Prefer a successful push or manual workflow run for the exact source.
2. Sign in to GitHub and download **frontend-dist** from the run’s **Artifacts** section. GitHub retains these artifacts for three days. For this run, the original archive expires on **23 December 2026 at 15:23 UTC**. If it has expired, ask a maintainer to run [release-check](../.github/workflows/release-check.yml) on a branch still pointing at that exact commit, or to supply the archived ZIP. Compare any new download against its own published digest.
3. For the original artifact, compare SHA-256 before extracting. The examples assume the downloaded file is named `frontend-dist.zip` in your Downloads folder.

```text
d11b0981d94ae523e67efafb93d1e816f1a9dd5152c352818c3a465db748797c
```

**Windows PowerShell**

```powershell
$zip = Join-Path $HOME 'Downloads/frontend-dist.zip'
(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
```

**macOS Terminal**

```bash
shasum -a 256 "$HOME/Downloads/frontend-dist.zip"
```

After a match, extract the contents into an empty `frontend/dist/` inside the source checkout. Make sure `frontend/dist/index.html` and `frontend/dist/assets/` are direct children. An additional `frontend-dist/` layer prevents FastAPI from finding the interface. Leave any previous working build intact.

Skip npm and follow the [platform commands](../README.md#quick-start). The archive contains browser assets only. Python, Cedar and local demo initialization are still required.

If building from source, use Node.js 22 as in CI. On Windows, `npm.cmd` also works when PowerShell cannot execute the npm script. Run `npm ci`, `npm run typecheck`, `npm test` and `npm run build` from `frontend/`. Return to the root to start FastAPI.

## First login and updates

The hidden prompts in `scripts.init_demo` ask for the **reader** password first and then the **reviewer** password. Use distinct local demo passwords. Normal initialization preserves existing accounts. Keep credentials, local keys, databases and generated packages off camera and out of Git.

| Local account | Fictional call sign | What Cedar permits |
| --- | --- | --- |
| `demo-reader` | BAAZ (बाज़) | List eligible collections and read or query current, valid public guides |
| `demo-reviewer` | DHRUV (ध्रुव) | Also read or query eligible reviewer material, import TrustPacks and inspect audit events |

Only the local account authenticates. The masked profile, rank and call sign are fictional display fields. Neither role can read or query a superseded or invalid pack through the protected library.

Open `http://127.0.0.1:8000` exactly. Use one worker. A different host or port will fail the HTTP checks. On a later start, restore the Cedar environment variable, activate the same environment and repeat only the server command. Every backend restart requires a fresh sign-in. If a blank page or a missing interface appears, check the extracted file layout before restarting. If startup fails, check the pinned Cedar path and local publisher registry.

For the full walkthrough, begin with **no installed winter version** in a separate prepared workspace. If you already imported v2 using the quick start, older v1 is correctly rejected. In **Manage Updates**, choose a file from `demo/signed/` and select **Verify and install**. Keep the files from that run together. Regenerating an installed version changes its signed timestamps and may cause a version conflict.

## Recording plan

This is a suggested **2 minute 40 second** demonstration for the [Winter Hacks brief](https://www.wemakedevs.org/aws/winter). Use only the fictional demo and public sources.

| Time | Show on screen | Explain |
| --- | --- | --- |
| 0:00–0:20 | Disconnect Wi-Fi and Ethernet, open the local app and introduce the two packing lists. | A person preparing to leave in winter needs to identify the current guide without a signal. |
| 0:20–0:50 | As the reviewer, import `winter-public-v1.kavach`. In Knowledge Watch, open and mark v1 reviewed. Link a Pocket Note to a passage. | Open the Knowledge Passport to identify the publisher and edition. |
| 0:50–1:20 | Install `winter-public-v2.kavach`. Check Knowledge Watch, the old note link and My Readiness. | The old passage is withheld and the fictional checklist gains one spare torch battery. Public guidance is unchanged. |
| 1:20–1:45 | Try `tampered-v3.kavach`, then reimport v1. Show v2 still current. | An altered payload fails verification. A valid older package fails the version check. |
| 1:45–2:15 | Import `reviewer-training-v1.kavach`. Show the [Cedar rule](../backend/policies/policy.cedar), sign in as the reader and open TrustLens. | Explain the reviewer’s update rights. Show the installer’s actual allow and deny output or the protected integration test. Hidden buttons alone cannot demonstrate authorization. |
| 2:15–2:40 | Search for `spare torch battery` and inspect the receipt. Search for the fictional reviewer marker `KAVACHFROSTCANARY42`. | The reader gets an exact authorized passage and no supporting evidence for the restricted marker. Reconnect after recording. |

![TrustLens shows the local database and AWS Cedar checks separately from the offline architecture explanation](assets/trustlens.png)

## Trust boundaries

- **Import.** FastAPI checks the session, CSRF and Cedar permission before parsing the upload. Verification uses a separately installed publisher registry. It checks the Ed25519 signature over the domain and exact payload bytes, scope, document hashes and validity. A single SQLite transaction checks the version, activates the new edition, updates FTS5 and records acceptance. A rejected update can leave an audit event without changing active knowledge.
- **Reading.** The backend verifies active packs, applies Cedar access decisions before ranking and reconstructs excerpts from the signed source. It checks session, version, eligibility and excerpt again before release. Shared BM25 statistics can still affect ranking and timing.
- **Local state.** Passwords use Argon2id. Sessions use hashed identifiers, an HttpOnly cookie and session-bound CSRF. The server uses plain loopback HTTP. A local administrator can change binaries, policies, storage or the clock. There is no online key revocation or tamper-proof audit log. Protect the signing key.
- **Personal reminders.** Pocket Notes, review acknowledgements and checklist progress are temporary. A reload or sign-out clears them. Checklist progress also clears when its source changes. Use fictional information only.
- **Scope.** The app provides attributed public paraphrases and a fictional exercise. It provides no live forecast or medical advice. It has no security accreditation, independent penetration test or operational deployment. The team makes no claim of meeting the iDEX challenge. External source links need connectivity. The local service indicator describes backend checks only.

## Engineering references

Read the [candidate evidence](candidate-evidence.md) for this revision. The [architecture](architecture.md), [security design](security.md), [setup notes](setup.md) and [foundation security policy](../SECURITY.md) retain earlier planning status. See the [contracts](contracts.md), [HTTP boundary](http-auth-boundary.md), [Cedar schema](../backend/policies/schema.cedarschema), [protected workspace](../backend/app/workspace.py), [AI evaluation](ai.md) and [earlier integration results](results.md) for implementation context.

Vanshaj worked on the foundation, authentication, HTTP boundary, retrieval, AI evaluation and demo corpus. Jaineesh Patel worked on shared configuration and models, Cedar policies, installation and protected API integration. Nishit Patel worked on storage, verification, audit, publisher tooling and the React interface.
