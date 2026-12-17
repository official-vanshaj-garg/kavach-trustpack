# Local AI, Retrieval & Citation Validation Design

**Owner:** Developer A — Vanshaj

> [!NOTE]
> **Status:** Planned design for Stage 1.6, pending joint approval. No AI or retrieval tests have run. Neither `backend/app/services/retrieval.py`, `backend/app/services/local_ai.py`, `scripts/benchmark.py`, nor the demo corpus are implemented yet.

## 1. Objectives

Provide evidence-grounded winter-preparedness assistance completely offline using local SQLite FTS5 retrieval and a locally hosted Gemma model via Ollama, without compromising trust or authorization boundaries.

## 2. Planned Pipeline Components

### Deterministic Chunking

Developer A implements pure chunking over exact verified text. For identical inputs, preserve the same zero-based chunk numbers and boundaries. Chunks contain at most 900 characters with at most 100 characters of overlap. Use zero-based, end-exclusive Python Unicode offsets into the original signed text. Preserve whitespace and normalization exactly.

```python
chunk.text == original_text[chunk.start_offset:chunk.end_offset]
evidence.excerpt == original_text[evidence.start_offset:evidence.end_offset]
```

### SQLite FTS5 Retrieval & Evidence Selection (`backend/app/services/retrieval.py`)

- Developer B owns all writes, including chunk storage, FTS indexing, reconciliation and rebuilds. Complete any expiry or registry cleanup writes in a separate transaction before opening the read snapshot. Eligibility is independent of cleanup.
- B authenticates the session, verifies the current signed package, checks scope and expiry and obtains real Cedar `QueryPack` permission. A's read-only retrieval receives only eligible documents and a borrowed connection. Apply the allowed IDs in SQL before ranking and limiting.
- Rank by ascending BM25 and stable chunk ID. Shared statistics leave residual ranking and timing side channels. Exclude denied text, titles and counts from the prompt.
- Reconstruct excerpts from verified text using exact offsets. Reject mismatched index data. Return at most **six hits** and **3500 total excerpt characters**. Assign request-scoped citation IDs `C1` through `Cn` after ranking. Never use database chunk IDs as model citations.

### Local Ollama & Gemma Integration (`backend/app/services/local_ai.py`)

Use `httpx` only with `http://127.0.0.1:11434/api/chat`, preferred `gemma4:e2b` and optional local fallback `gemma3:1b`. Disable redirects and inherited proxies. No cloud inference, tools, permission decisions or model-controlled actions. Treat the question and signed passages as untrusted data.

Allow one model request in flight. Enforce a **60-second total wall-clock deadline** across connection, generation, body reading and validation. Bound the response before parsing under [P8](contracts.md#8-local-evidence-selection). Discard late or oversized output. A client timeout does not prove generation stopped. Keep the slot blocked until completion, confirmed cancellation or verified idle.

### Citation validation and release

Validate strict JSON with Pydantic. Require the [contracted output fields](contracts.md#8-local-evidence-selection), an explanation of at most 600 characters and at most three unique citation IDs from this request. Reject malformed responses, invented IDs and extra fields. Omit generated explanations in the MVP.

| Outcome | Planned response |
| --- | --- |
| No authorized hits | `no_evidence`. Skip inference and return no answer or citations. |
| Valid `supported` with 1–3 IDs | `ai`. The backend composes the only authoritative answer from the selected exact excerpts. Preserve their citation IDs and provenance. |
| Valid `insufficient` with no selected IDs and retrieved passages | `sources` with actual model tag and empty answer. Label the passages as related sources with insufficient support. |
| Model unavailable, invalid, oversized or timed out with passages | `sources` with null model and empty answer. Explicitly label AI unavailability and show only eligible sources. |

Before releasing any result, B uses a fresh snapshot to revalidate session, Cedar permission, trust, expiry, version and exact source bindings. Discard stale results. Trust or authorization failures block disclosure, including source-only fallback.

## 3. Planned Evaluation & Demo Corpus

- Follow the [demonstration content policy](../SECURITY.md#demonstration-content) for reviewed sources and explicitly labelled fictional content in `demo/content/` and expected outcomes in `demo/expected/`. Keep locally signed packages out of Git.
- A and B jointly test unauthorized evidence exclusion and stale inference results. B owns end-to-end authorization tests.
- Automated evaluation and latency/grounding checks will be implemented in `scripts/benchmark.py` and AI unit/security tests in later stages.
