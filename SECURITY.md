# Security Policy

## Scope & Disclaimer

**KAVACH TrustPack** is an independent, defence-inspired hackathon prototype built for **AWS Winter Hacks 2026**.

- It is **not** an official military application.
- It uses **only** public information and explicitly labelled fictional demonstration data.
- It carries **no security accreditation** and is **not production-ready**.
- At the current stage (**Stage 1.6 foundation review**), no security controls, authentication, cryptographic verification, or Cedar policy enforcement have been implemented yet.

## Planned Security Architecture

When implemented in later stages, the prototype is designed around these mandatory rules:

1. **Fail-Closed Verification & Authorization**: Cryptographic verification (Ed25519 signatures, SHA-256 content hashes, publisher trust registry, expiry, and monotonic version checks) and AWS Cedar backend authorization must fail closed on any error or mismatch.
2. **Backend-Enforced Authorization**: Real AWS Cedar evaluation on the FastAPI backend is mandatory; frontend checks are strictly presentational and never authoritative.
3. **Verified Knowledge Gate**: Only verified, current, and authorized content may reach SQLite FTS5 retrieval or the local AI assistant.
4. **Local-Only Inference & Loopback Binding**: FastAPI and Ollama must bind strictly to loopback addresses (`127.0.0.1`), with no silent fallback to cloud AI services.
5. **Unprivileged AI Boundary**: Local Gemma may select request-scoped citations from authorized evidence. Only the backend composes authoritative answers from exact excerpts. The model cannot execute tools, grant permissions or modify trusted data.

## Known Prototype Limitations

- **Unimplemented Controls (Stage 1.6)**: All runtime code is currently absent; security properties listed in project docs describe planned design targets.
- **Single-Node Local Prototype**: Intended for local loopback demonstration on a single workstation, not hardened for multi-user network exposure or hostile physical access.

## Demonstration content

The repository may include reviewed and appropriately attributed public sources, original summaries of public guidance, explicitly labelled fictional demo content, synthetic test fixtures, fixture-generation scripts and expected outcomes. Exclude real personal information and confidential or operational military material from every input, fixture and expected result.

Check redistribution rights and comply with applicable licences and attribution requirements before including third-party material. Public availability alone does not grant permission to redistribute. Record the source, attribution and applicable terms. If permission is unclear, leave the material out.

Keep generated signed packages under `demo/signed/` local. Only its `.gitkeep` placeholder belongs in Git.

## Handling Secrets & Sensitive Artifacts

- **Never commit** `.env` files, private signing keys (`*.pem`, `*.key`, `*.priv`), credential files, SQLite databases (`*.sqlite3`), runtime `data/`, or model binaries, including locally generated weights.
- **Never introduce** credentials, real personal, military, classified or confidential information into the repository, issues, or demonstration datasets.

## Responsible Vulnerability Reporting

If you discover a security issue, secret exposure, or policy bypass in this repository:

1. **Do not** disclose exploit details or leaked credentials in public GitHub issues or pull requests.
2. Contact the repository maintainers privately via GitHub private vulnerability reporting (if enabled on `https://github.com/official-vanshaj-garg/kavach-trustpack`) or reach out directly to the lead maintainer (`official-vanshaj-garg`) before public disclosure.
3. Include a clear description of the affected component, reproduction steps, and potential impact.

Because this is an active hackathon prototype (submission deadline: 20 December 2026, 6 PM IST), reports will be triaged on a best-effort basis within project scope.
