# SPEC-V02-02B — Live attempt status and quota audit

Baseline `0a0d536b9ea75f9451baf4362325955841fc2ca5` on `phase3/completion`. See the [initial Q&A audit](SPEC-V02-02A-qa-audit-prompt-and-quota100.md).

## Read-only observations and root cause

PostgreSQL SELECTs with read-only transactions and SQLite URI `mode=ro` with `PRAGMA query_only=ON` matched the four-field key (owner, conversation, user message, attempt) in memory. All 46 PostgreSQL attempts were pending with a dispatch claim. Exactly 29 matched a saved SQLite result, including two cache hits. The other 17 had claims and no matching result. Every SQLite row matched PostgreSQL. The filtered journal showed nine startup-denial markers and no timeout or SQLite exception markers in the inspected interval. These aggregate markers cannot be attributed to individual queries.

`_run_arvan_send` committed T1, T2 and the claim before queueing. The live worker wrote READY results to SQLite and kept both success and failure responses in memory. It never invoked the PostgreSQL status writer after dispatch. Queue, rewrite, retrieval, generation and persistence failures could all reach an in-memory UNKNOWN result, which expired or disappeared on restart. REVIEW_REQUIRED also stayed memory-only. The 17 historical omissions cannot be assigned individual causes from these records. The two saved cache hits establish that a cache hit can persist a result.

## Correction and limits

- A post-commit callback re-admits the original authenticated session in the same transaction as the status write, under the existing History role and owner RLS. REVIEW_REQUIRED writes `failed` / `LIVE_REVIEW_REQUIRED`. Explicit timeout writes `attempt_unknown` / `LIVE_TIMEOUT` because provider delivery can be ambiguous. Other ambiguous failures use bounded queue/execution reasons. No automatic redispatch is introduced.
- Failed or ambiguous outcomes can also be stored in the existing owner-scoped SQLite staging result store with their bounded reason. Authorized API/UI recovery can read these outcomes after a PostgreSQL transition. Terminal statuses survive memory expiry. A revoked session or failed write can still leave a pending row. This change does not backfill the 46 historical attempts.
- A READY staging answer, NO_ANSWER or conversational reply remains separate from strict Product History. Existing `answer_committed` requires an actual Product T3 answer and valid provenance. A successful staging outcome cannot currently be represented as a successful terminal PostgreSQL state. Closing that gap requires a separately approved staging lifecycle schema or verified Product provenance. No success is mislabeled as failure or committed Product T3.

## Quota

The protected runtime config explicitly sets `default_daily_limit=20`. `user_daily_limit_overrides` had zero numeric overrides and one unlimited override. The API service's systemd environment and its one EnvironmentFile provided no inspected quota key. The audit emitted only allowlisted numeric values and aggregate override counts. The code default is already 100. A future authorized rollout must set the explicit default to 100 while preserving the existing unlimited exemption. No tracked staging deploy template declares 20, and no live setting was changed.

## Verification

Local quota/dispatch pytest suite ran 19 cases with the HTTP 429 fixture deselected because the local environment lacks PyJWT. Web lint, typecheck and 143 unit tests passed. The existing hosted PostgreSQL/mTLS signed-session suite now also exercises the same status writer, two owners, a timeout transition, a failure transition and revoke denial. The dedicated dispatch test verifies the timeout completion fires once and prevents generation when retrieval times out.
