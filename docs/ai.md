# Retrieval and local evidence selection

**Developer A · 18 December 2026 · Consolidated review**

**Keep source-only enabled.** On the twelve fixture questions, FTS5 ranked the expected document first for all eight supported queries. Gemma selected exactly the expected sources for only three of them. Selection remains experimental. Shared settings, the production import pipeline, real Cedar enforcement and protected API integration belong to Developer B.

## Runtime boundary

The protected caller must authenticate, verify signed content, check current versions and expiry, and obtain Cedar authorization. B must complete any index reconciliation before opening the read snapshot. A's read-only [retrieval service](../backend/app/services/retrieval.py) receives that snapshot and the allowed VerifiedDoc list. It checks document, pack, version and FTS bindings and applies the allowed set in SQL before ordering by BM25 then chunk ID. Shared index statistics can affect rank and timing.

Before matching, retrieval checks that the collection points to its own highest retained version. It compares the complete ordered chunk set for each allowed current document against deterministic slices, including chunks that would otherwise never match. This costs work proportional to the allowed corpus on each meaningful search. It cannot detect restoration of an entire older database or replace signature checks and FTS maintenance.

Chunks use zero-based, end-exclusive Python string offsets, at most 900 characters and 100 characters of overlap. Retrieval checks cached slices against deterministic chunks of verified text. At most six complete excerpts totaling at most 3500 characters receive request-local IDs `C1` through `Cn`. A broken binding raises `EvidenceIntegrityError`. B must close the snapshot before inference and recheck the session, permissions, expiry, current versions and source bindings before returning **any** result, including fallback.

[The selector](../backend/app/services/local_ai.py) accepts only the question, supplied Evidence and trusted settings. It cannot establish whether an Evidence instance is authorized. Never expose this function as an endpoint accepting browser-provided evidence or settings. It does no document lookup, signing or policy evaluation.

| Situation | AskResult and presentation |
| --- | --- |
| No hits | `no_evidence`, no citations, no answer, null model, no inference |
| AI disabled | `sources`, all passages, empty answer, null model. Label “Sources only · AI disabled” using backend configuration. |
| Valid insufficient selection | `sources`, all passages, empty answer and actual model tag. Label “Insufficient evidence”. |
| Unavailable, invalid, oversized, timed out or unsafe to dispatch | `sources`, all passages, empty answer and null model. Label “AI unavailable”. |
| Valid supported selection | `ai`, actual model tag and 1–3 unique current citations in selected order. Only the exact excerpts, joined by two LFs, form the answer. |

A valid selection can still be irrelevant. No model explanation is displayed. A null model alone cannot distinguish disabled operation from failure. Real authorization, integrity and database errors must propagate to the protected caller.

## Configuration and safety

- Shared `Settings` currently lacks a switch. A missing flag disables inference. Proposed handoff to B is a backend-only boolean `ai_enabled`, default false, requiring explicit operator and team approval. No environment variable for this feature was added. Only the benchmark uses an evaluation subclass. The shared default model remains `gemma4:e2b`. Batch 2 selected installed `gemma3:1b` for CPU testing given the reported Gemma 4 GPU failure. No automatic failover.
- HTTPX sends only to `http://127.0.0.1:11434/api/chat`, with inherited proxies and redirects disabled. No tools, prior turns or remote inference. System instructions separate untrusted JSON data from instructions. Prompt injection may still influence selection.
- Options are `num_gpu=0`, `num_thread=8`, `num_ctx=4096`, `num_predict=220`, `temperature=0`, `stream=false`. A conservative 3500 UTF-8 byte ceiling for the combined system and user messages leaves room for the template and output. This is a local implementation choice, not a tokenizer measurement. It can skip long or multilingual requests even within P7's separate character budget. No evidence is truncated.
- Require identity encoding and count response bytes incrementally up to 65536. Check the completion envelope and tag, reject duplicate JSON keys, and strictly validate the three P8 fields. The request schema restricts IDs to this request. Backend checks membership, uniqueness, count, status consistency and the 600-character explanation limit. The service does not log questions, prompts, output or credentials.
- One worker thread and a process-local lock guard the single-flight call. A monotonic deadline caps caller waiting at the configured timeout, at most 60 seconds, including dispatch, reads and validation. Late answers are discarded. The wait deadline cannot terminate Ollama. A complete fixed-length reply arriving late can confirm completion only with a valid outer envelope, matching model and `done: true`. Invalid inner selections after confirmed completion do not block reuse. Ambiguous failures such as an interrupted body can block calls for the process lifetime. Verify the runtime is idle before restarting the backend. Do not use a loaded-model listing as proof of idle.
- B owns atomic admission, HTTP 429, cancellation and recovery across restarts. `inference_busy()` is advisory only. No cross-process locking or automatic idle detection. Jointly test revocation and version changes during live inference before release.

## Unsigned corpus and attribution

Sources reviewed 18 December 2026. These are original summaries for a fictional demonstration. They do not provide live forecasts, official quotations or military guidance. No source PDF is bundled. Follow the [content policy](../SECURITY.md#demonstration-content) before redistribution.

- The [India Meteorological Department cold-wave leaflet](https://mausam.imd.gov.in/mumbai/mcdata/eng_cwave.pdf), page 1, informs `prepare`, `layers` and `exposure`.
- The [NCDC Ladakh State Action Plan](https://ncdc.mohfw.gov.in/uploads/pdf/state35.pdf#page=162), printed page 152, Cold Wave/Frost, informs `supplies` and `warnings`.
- [Public v1](../demo/content/winter-public-v1.json) and [public v2](../demo/content/winter-public-v2.json) share all five public sections. Only the fictional checklist changes, adding one spare torch battery. [Reviewer v1](../demo/content/reviewer-training-v1.json) contains one fictional note with a unique test marker.
- These are logical source inputs. B's publisher tooling must supply signer identity, dates, exact hashes, payload and signature. No signer, keys or signed packages are included. Verify field mapping with B before import.

## Reproduce the evaluation

Use the project interpreter from the repository root. The first command is source-only. The second explicitly evaluates the installed local model and requires a running loopback Ollama server. The benchmark queries local `/api/ps` for load state separately from the selector. It never downloads models.

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark
.\.venv\Scripts\python.exe -m scripts.benchmark --live
.\.venv\Scripts\python.exe -m pytest backend/tests/unit/test_local_ai.py backend/tests/unit/test_ai_corpus.py -q
.\.venv\Scripts\python.exe -m pytest backend/tests/unit -q
```

The [benchmark](../scripts/benchmark.py) indexes public v2 and reviewer v1 in temporary in-memory SQLite FTS5, then uses synthetic reader and reviewer lists. The canary query returned zero reader hits and one reviewer hit. A separate mock transport test checked the actual serialized reader request for a neutral overlapping query. These checks do not exercise real Cedar, signatures, protected routes or offline deployment.

The [answer key](../demo/expected/winter-public-v2.json) was authored separately from the retriever before model runs. Each supported case requires the exact expected set of document IDs and the specified literal excerpt within the selected text. Extra citations fail. Human review of the key is pending. A correct unsupported outcome requires no hits or a valid insufficient decision. A technical fallback earns no semantic credit. Test doubles measure protocol behaviour only.

The benchmark reports requests skipped by the message byte cap separately from model attempts and technical fallbacks. For source-only runs use the retrieval and canary metrics. Model selection metrics require an explicit live run.

### Historical Batch 2 CPU evaluation · 18 December 2026

These measurements predate the consolidated review. Only the source-only benchmark and automated tests were rerun during review. The three prompts used the same questions and scoring rules. The current selector contains only the final prompt.

Ollama 0.40.23 reported `gemma3:1b`, GGUF Q4_K_M, 999.89M parameters, llamacpp, 4096 loaded context and zero VRAM bytes. Model digest `97558784bdc9175075a72655bf360b15da17df6b3b9e5182af9f8c0c8e58ba7c`. The temporary loopback server was stopped after evaluation.

| Instructions tried on the same cases | Valid selections / calls | Exact supported / 8 | Correct unsupported / 4 | False support | Technical fallback | Warm median |
| --- | --- | --- | --- | --- | --- | --- |
| Initial | 9/10 | 2 | 2 | 2 | 1/10 | 1.6245 s |
| Explicit refusal example | 10/10 | 0 | 4 | 0 | 0/10 | 2.125 s |
| Final single-best-passage prompt | 8/10 | 3 | 2 | 0 | 2/10 | 1.905 s |

All runs skipped the dosage and restricted-note questions because retrieval found no eligible hits. With the final prompt, the forecast and inventory questions reached the model and both fell back without a usable selection. Neither was a validated refusal. The model exactly selected the warnings, checklist change and wet-clothing answers. The other five supported cases included extra passages. Final strict outcomes were **5/12**, including the two no-hit cases. No false support occurred in this run, but neither unsupported model call produced a valid decision.

Timing covers `answer()` with retrieval and load-state probes excluded. Final cold start after unloading was 3422 ms. Seven warm validated calls took 1953, 1905, 2640, 1875, 1890, 1750 and 1984 ms. The two warm fallbacks took 2327 and 2359 ms. Median across all nine warm attempts was 1953 ms.

The supplied earlier baseline reported 12/12 valid JSON, 7/12 correct selections, three false supports and 2.405 s warm median. This benchmark scores full validated selections rather than syntax alone and routes two questions around the model. It does not record raw invalid outputs or their exact causes. The cases were reused for prompt development. These small, non-independent samples cannot establish generalization or a speed improvement.

**Release recommendation.** Retain source-only operation. Require independent review of the key, new held-out semantic cases, team approval, and integrated trust, permission and cancellation checks before enabling model selection.
