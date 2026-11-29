# SPEC-V02-2 — SPEC-03E candidate, admission, and load-test diagnostics

Base `35c00efffd132bdf7620eaaf9cced0ee6a0dc3fe` on `phase3/completion`. The [5×10 results](SPEC-V02-1-LOAD-5X10-results.md) are the live baseline for this change.

## SPEC-03E

Read-only reference `RAG_finance`, `feat/track4-recall-daneshbonyan` at `b41811c751431894f879c36be5a51dc25d2ae532`. The Track 4 summary, SPEC-03E rule lock and SPEC-03F timing harness identify the rule as `ADOPT_FOR_CANDIDATE_TRACK`. Weighted RRF uses quota 0.80 and character 0.20 with k=10 and candidate ID tie-breaking. The first omitted ONNX Top-10 candidate may replace rank 10 only when it strictly precedes the existing tail in both ONNX and quota order. Ranks 1–9 are preserved.

`infra/nb23-v4/worker_startup_state.py` applies the rule before splitting cold and snapshot-reused retrieval. `infra/nb23-v4/worker.py` selects the candidate with `NB23_CP45_STARTUP_STATE=1` and `NB23_SPEC03E=1` and segregates its response-cache fingerprint from the baseline. The Worker Dockerfile exposes `--build-arg NB23_SPEC03E=1` for the candidate image. The default build retains the baseline. The Qdrant client ownership and cleanup path is shared. Candidate ranking may intentionally change Top-10 and Context Hash relative to the baseline. Candidate cold/warm equivalence and worker RSS on the target need release validation.

## Load-test failures

| Cohort | Evidence | Implementation and remaining proof |
| --- | --- | --- |
| 15 contract holds | The 15 polls ended with REVIEW_REQUIRED. SQLite recorded CONTRACT_GATE_HELD and PostgreSQL recorded LIVE_REVIEW_REQUIRED. The historical evidence lacks the producer issue codes and rejected candidate. | The gateway still requires valid evidence and quotations. Dispatch now persists a private allowlisted review-reason category without payloads. Historical per-attempt causes and false-positive corrections remain open. |
| Two execution errors | Both ended UNKNOWN after approximately 100 seconds in generation. The historical evidence records a generic execution code without the exception class. | Wrapped provider timeouts and other URL transport failures now get distinct operational codes. Regression tests exercise both paths. Neither historic failure can be attributed to those paths from the available evidence. |
| Ten admission rejections | All ten HTTP 503 responses were concentrated in one session. Median recorded queue time was 71.236 seconds. | Admission reserves at most one of the four process-local slots per authenticated owner. Each executor wait is capped at 30 seconds, with expired work completed as LIVE_QUEUE_TIMEOUT and its slot returned. This bounds queue residence per stage. The single retrieval worker still limits throughput. |
| Busy UI | ENGINE_BUSY requires a clear, actionable response. | The API returns Retry-After 5, the mTLS Web proxy forwards bounded delay, and the client renders it in Persian. A pending live attempt prevents additional submissions across drafts and conversations in that tab. API owner admission also covers other tabs and sessions. |

## Verification

- `python3 -B -m unittest discover -s tests/phase3/foundation -p test_nb23_snapshot_reuse.py` — 7 passed, including ranking and fail-closed source-anchor tests. The candidate overlay fixture matched 100/100 cold and reused outputs and Context Hashes with at most one live client. Existing offline Qdrant lifecycle fixture reported 100/100 parity and 20 KiB peak RSS growth in this run. This measures the lifecycle fixture.
- `/private/tmp/rag-arvan-pytest/bin/python -B -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_arvan_live_dispatch.py -k 'not live_api_exhaustion_response'` — 36 passed, 1 deselected and 5 subtests passed. Running the deselected signed API test separately stopped at import because the local virtualenv lacks PyJWT.
- `python3 -B -m unittest discover -s tests/phase3/contracts -p 'test_*.py'` — 71 passed.
- From `apps/web`, `npm run lint`, `npm run typecheck` and `TMPDIR=/tmp npm test` passed. Node ran 145 tests with zero failures.
- The changes cover `apps/api/product_session_api.py`, the four Web modules for the upstream reply, History proxy, History client and chat, the Worker, its Dockerfile and startup overlay, the two dispatch/telemetry modules and three regression test files.

## Release status

Implementation and local fixture verification are separate from live acceptance. Repeat the original 5×10 workload on the release candidate, compare hold categories, timeout and 503 rates by user, and measure candidate retrieval parity and RSS before increasing concurrency. The existing Arvan release was undisturbed. Supervisor acceptance and the live replay are pending.
