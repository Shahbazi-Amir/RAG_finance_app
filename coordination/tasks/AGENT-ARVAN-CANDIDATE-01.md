# AGENT-ARVAN-CANDIDATE-01

## ARVAN-CANDIDATE-01.1 · Arvan invited staging dispatch

**Status** review · **Implemented** candidate source and templates · **Tested**
local evidence below · **Accepted** pending supervisor approval of the rollout.

**Baseline.** `RAG_finance_app`, authorized branch
`deploy/arvan-100users-candidate`, observed starting HEAD
`0e46ef318c41901ded4adc64480e2f78e38e0556` above worker integration `6bb08b5`
and PR #143 `2373078`. The upstream Engine SHA-256 is
`91a1a34628f221f7f8bc892a0fb6a917328817dae1328856d84aad7f880f406e`, observed in
the existing local bundle. The DB #56 claim source is `b0ba6dbf6100109cb58f8cb49da808839d68c5f0`,
blob `031d2f438f000154eb4e2b374ce42181b3d812b3`, as pinned by
[the Foundation workflow](../../.github/workflows/foundation-api53-db56-claim011-http.yml).
Arvan runtime, C340 inputs, DB socket inventory and server latency figures are
user-reported. Host operations and live calls were outside this checkpoint.

**Canonical links for Foundation.** Module 06 activity 3
(`P3M06-A03`, L333), Module 10 activities 5 and 9 (`P3M10-A05/A09`, L434/L438),
Module 11 activity 1 (`P3M11-A01`, L455), Module 14 activity 5 (`P3M14-A05`, L554),
and Module 18 activities 1, 4 and 9 (`P3M18-A01/A04/A09`, L658/L661/L666).
Source sections are in the [modular roadmap](../../references/phase2/roadmaps/RAG_finance_phase3_modular_execution_plan.md).
Operational overlays `P3OP04-R11`, `P3OP05-R07`, `P3OP06-R01/R03/R09` are
evidence links only. Scope is the claim/replay boundary, provisional quotes,
offline worker packaging and ingress template. The canonical checklist remains
under Foundation ownership.

**Implemented paths**

- `apps/api/private_staging_asgi.py`, `apps/api/product_session_api.py` and
  `src/phase3/rag_runtime/arvan_live_dispatch.py` select the live path through
  the protected startup config, existing mTLS/RS256 and signed DB session fence.
  A definitive 011 claim commit precedes an enqueue. A signed GET reads an
  owner/session/attempt-bound temporary staging result.
- `apps/web/app/api/product-capabilities/route.ts`,
  `apps/web/src/auth/server/private-staging.ts`,
  `apps/web/src/auth/server/product-session.ts`,
  `apps/web/src/history/client.ts`, `apps/web/src/history/proxy.ts`,
  `apps/web/src/ui/attempt-checkpoints.ts`, `apps/web/src/ui/product-chat.tsx`
  and `apps/web/src/ui/runtime-capability.ts` enable the protected policy,
  correlate the result GET and render producer-checked quotes.
- `infra/nb23-v4/Dockerfile.arvan-worker`, `infra/nb23-v4/worker.py` and
  `infra/nb23-v4/arvan_gateway.py` add legacy COPY/chmod, the private serial
  worker socket and exact Arvan response compatibility after Engine SHA verification.
- `infra/postgres/migrations/011_external_dispatch_claim.up.sql` is the
  unchanged DB #56 blob. The [API session 011 workflow](../../.github/workflows/api-session-011.yml)
  tests Login/History/Revoke and uses an independent numbering convention.
- `infra/arvan-staging/ROLLOUT.md`, `infra/arvan-staging/run-worker.sh`,
  `infra/arvan-staging/render-nginx-proof.py`,
  `infra/arvan-staging/keycloak.compose.yml`,
  `infra/arvan-staging/nginx/ragfinance.ir.conf`,
  `infra/arvan-staging/nginx/idp-staging.ragfinance.ir.conf`,
  `infra/arvan-staging/systemd/rag-arvan-api.service`,
  `infra/arvan-staging/systemd/rag-arvan-bootstrap-oidc.service`,
  `infra/arvan-staging/systemd/rag-arvan-web.service` and
  `infra/arvan-staging/systemd/rag-arvan-worker.service` provide the reviewable rollout.
- `tests/phase3/api/test_arvan_live_dispatch.py` and
  `tests/phase3/ui/arvan-live-dispatch.test.mjs` cover the overlay,
  serialized retrieval, independent HTTP lane, result scoping and mode fencing.

**Decisions.** The original Engine bytes pass their original SHA check before
a narrowly anchored Arvan overlay is applied. The response accepts the exact
Arvan Flash alias and accepts absent reasoning counts only for the approved
Flash profile with thinking disabled. Explicit invalid or nonzero reasoning
stays held. The worker remains offline. Four admitted requests share one
retrieval lane and two generation HTTP lanes. Results are held in process
memory for up to 15 minutes and use a staging-only DTO while semantic and
locator verification remain pending. Raw Gateway response files are confined
to request-scoped private scratch storage. The frozen Product Answer contract
and no-dispatch handler retain their existing behavior.

**Local evidence**

- `python -m pytest -q tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_staging_preflight.py tests/phase3/api/test_staging_no_dispatch.py -rs`
  with Python 3.11 and a cache-only venv gave **27 passed, 1 skipped** (Linux
  pidfd test). Five subtests passed.
- With cached OpenSSL 3.5.9 first on PATH, `OPENSSL_CONF=/dev/null TMPDIR=/tmp
  python -m pytest -q tests/phase3/api/test_staging_private_asgi.py` gave
  **14 passed**. The initial default LibreSSL run failed at certificate setup.
  Cached OpenSSL also needed an explicit config path.
- The broader `python -m pytest -q --continue-on-collection-errors tests/phase3/api tests/phase3/contracts`
  recorded **232 passed, 10 skipped, 1 dependency failure and 20 errors**.
  Fourteen certificate setup errors were recovered in the focused rerun.
  Six collections still require PyJWT and one setup still requires cryptography.
  No dependencies were downloaded.
- With Node 22.16.0 in `apps/web`, `npm run typecheck`, `TMPDIR=/tmp npm test`
  and `npm run build` passed. The first Node test run used macOS's default
  temp path and hit two CI-store path guards. The corrected run passed
  **138 tests**. Build reported two existing filesystem-tracing warnings.
- `git diff --check`, `sh -n infra/arvan-staging/run-worker.sh`, `bash -n`
  on rollout command blocks, Python compilation and Keycloak Compose YAML
  parsing passed. `git hash-object infra/postgres/migrations/011_external_dispatch_claim.up.sql`
  matched the expected DB #56 blob. Docker service validation needs a Linux
  deployment test environment.

**Open and next action.** Explicit supervisor approval is pending for the
[exact rollout commands and preconditions](../../infra/arvan-staging/ROLLOUT.md).
Resolve host package and image reachability, Ubuntu/Keycloak pins, private
service-user material, PostgreSQL clone and least-privilege checks, and
certificate issuance before enabling the paid invited smoke. Confirm corpus
authorization, Gateway data/budget scope and two-account verification. No
Arvan mutation, benchmark, migration, provider request, or E2E staging test was
run. No Module 00/01, full security, durable live Product history, or 100-user
Gate is accepted.

## ARVAN-CANDIDATE-01.2 · Durable staging turns and responsive chat

**Status** review · **Implemented** source and test changes below · **Tested**
as scoped below · **Accepted** pending supervisor acceptance and live evidence.

**Baseline.** Observed `RAG_finance_app` on `deploy/arvan-100users-candidate`
at `b9880d60b6c379a2241a8772d6be208940885cb0`. The existing Arvan engine pin
and 011 dispatch contract from checkpoint 01.1 are reused. Browser symptoms
were reported by the user. Runtime policy and deployment checks are separate
from fixture evidence.

**Roadmap.** Module 05 activities 4 and 8 (`P3M05-A04/A08`, session cookie
and expiry), Module 06 activity 3 (`P3M06-A03`, signed owner scope), Module 10
activities 5 and 8–10 (`P3M10-A05/A08/A09/A10`, answer evidence, storage
and retry), Module 14 activities 1–3, 5, 9–12
(`P3M14-A01/A02/A03/A05/A09/A10/A11/A12`, authenticated RTL chat),
and Module 18 activity 9 (`P3M18-A09`, staging release).
See [modular roadmap](../../references/phase2/roadmaps/RAG_finance_phase3_modular_execution_plan.md).
`P3OP06-R09` is the deployment overlay.

**Implemented paths.**

- `apps/api/history_api.py`, `apps/api/product_session_api.py`,
  `src/phase3/storage/postgres/repository.py`,
  `src/phase3/rag_runtime/arvan_live_dispatch.py`, and
  `infra/arvan-staging/systemd/rag-arvan-api.service`.
  Store newly completed producer-checked answers under the API's private
  persistent state directory, keyed by owner, conversation and original
  message, with attempt and producer metadata. Attach only results for user
  messages on the already owner-fenced History page. Derive missing titles
  from the first user question on the same signed owner scope.
- `apps/api/private_staging_bootstrap_asgi.py`,
  `src/phase3/auth/bootstrap_oidc.py`,
  `apps/web/app/api/auth/callback/route.ts`,
  `apps/web/src/auth/server/initial-store.ts`, and
  `apps/web/src/auth/server/private-staging.ts`.
  Opt-in longer staging policy keeps the signed Product session database
  ceiling and browser cookie aligned. Web enforces rolling inactivity at the
  private alias and leaves the existing SQL admission, mTLS and RS256 checks
  in place. Defaults are unchanged for the isolated fixture.
- `apps/web/src/history/client.ts`, `apps/web/src/ui/product-chat.tsx` and
  `apps/web/app/history/history.css`. Pair each answer with its question,
  poll with GET only, render collapsed exact quotes, and keep the composer and
  account controls in the viewport. Hide raw runtime IDs in chat text.
- `tests/phase3/api/test_arvan_live_dispatch.py` and
  `tests/phase3/ui/history-client.test.mjs`. Cover reopening the durable store,
  cross-owner and conversation isolation, attempt matching, and validating
  that a durable reply attaches only to a visible user message.

**Checks.** Mac `TMPDIR=/tmp npm --prefix apps/web test`: 139 passed.
`cd apps/web && npm run typecheck && npm run build`: passed (existing
Turbopack tracing warnings). Mac
`python -m pytest -q tests/phase3/api --ignore=tests/phase3/api/test_staging_private_asgi.py`:
216 passed, 10 skipped, with the test dependency path provisioned in /tmp.
The macOS OpenSSL executable rejected the TLS fixture's `-addext`. Rechecked
under Arvan's pinned Uvicorn/Python in an isolated /var/tmp source tree using
`python -m pytest -q` on `test_staging_private_asgi.py`,
`test_arvan_live_dispatch.py`, `test_staging_bootstrap_asgi.py`,
`test_staging_mtls_h11_network.py`, `test_staging_bootstrap_network.py`,
and `test_app_only_mtls_network.py`: 36 passed, 1 skipped (fixture engine
artifact omitted). Initial Linux test transfer omitted Pygments. Adding the
test-only dependency resolved collection. These runs make no live model calls.

**Open evidence.** Existing results evicted by the pre-update volatile cache
cannot be backfilled. Live two-turn/refresh/re-login verification requires
two approved paid requests. Loading the new Bootstrap lifetime on the host
requires permission to restart the Bootstrap unit in addition to API and Web.
No Module 00/01 or broader roadmap Gate is asserted.

## ARVAN-CANDIDATE-01.3 · Conversation continuity, repeat cache and daily admission

**Status** review · **Implemented** source and tests below · **Tested** local
and isolated Linux checks below · **Accepted** pending live verification.

**Baseline.** Observed `RAG_finance_app`, branch
`deploy/arvan-100users-candidate`, starting HEAD
`6046f9f0c61cd14cfc0596b1e5a69286c838d88c`. Existing NB23 engine/C028 pins,
011 claim contract, public PKCE client, and privately signed History are reused.

**Roadmap.** Module 05 activity 10 (`P3M05-A10`, proof/replay),
Module 06 activities 3–4 (`P3M06-A03/A04`, owner and background scope),
Module 10 activities 1, 3, 5, 8–10 (`P3M10-A01/A03/A05/A08/A09/A10`,
query context, evidence and admission), Module 14 activities 2–3 and 9
(`P3M14-A02/A03/A09`, History, chat and errors), and Module 18 activities 1
and 9 (`P3M18-A01/A09`, worker and release). See
[modular roadmap](../../references/phase2/roadmaps/RAG_finance_phase3_modular_execution_plan.md).
`P3OP06-R01/R09` are deployment overlays.

**Implemented paths and decisions.**

- `src/phase3/rag_runtime/arvan_live_dispatch.py`,
  `src/phase3/rag_runtime/arvan_turn_policy.py`,
  `apps/api/product_session_api.py`,
  `infra/nb23-v4/arvan_gateway.py`, and `infra/nb23-v4/worker.py`.
  Select four completed owner/conversation turns before committing the
  existing 011 claim. Run the C028-pinned rewrite after commit. Keep thread
  history out of the shared cache and out of the set of evidence eligible
  for quotes. Cache only successful standalone corpus answers under the
  worker, engine and overlay fingerprint. Read cache hits into the new
  owner's own durable turn. Quota SQLite admission is serialized and
  idempotent per owner, Tehran day and operation. An ambiguous PostgreSQL
  commit preserves its quota reservation.
- `apps/api/private_staging_asgi.py`,
  `src/phase3/auth/bootstrap_oidc.py`, `src/phase3/auth/service_proof.py`,
  `apps/web/app/api/auth/callback/route.ts`,
  `apps/web/src/auth/server/initial-store.ts`,
  `apps/web/src/auth/server/product-session.ts`,
  `apps/web/src/history/proxy.ts`, `apps/web/src/history/client.ts` and
  `apps/web/src/ui/product-chat.tsx`. Quota overrides match only account
  hashes derived from verified Keycloak claims and carried in private
  LIVE_DISPATCH RS256 proofs. Current aliases need a fresh login to acquire
  those hashes. API default and overrides load from the protected config;
  authenticated quota reads and 429 expose counts without identity labels.
- `tests/phase3/api/test_arvan_turn_policy.py` and
  `tests/phase3/ui/history-client.test.mjs` cover scoped memory, rewriting,
  cache bypass, expiry, quota/admission invariants and localized 429.

**Checks.** Mac `TMPDIR=/tmp npm --prefix apps/web test` 140 passed after
replacing an unsupported strip-only TypeScript constructor property.
`cd apps/web && npm run typecheck && npm run build` passed with the existing
Turbopack tracing warnings. Mac focused `pytest -q` on
`test_arvan_turn_policy.py` and `test_arvan_live_dispatch.py` 12 passed.
Isolated Arvan pinned-runtime pytest on the private ASGI, Arvan policy,
service proof, and real Bootstrap/ASGI mTLS tests exercises the network
boundaries without using the running staging services or making provider calls.

**Open evidence.** Live Arvan checks cover three approved sends, memory
resolution, quota decrements and repeat cache speed. Deployment must rebuild
the worker offline before starting the updated API. No Module 00/01 or
broader roadmap Gate is asserted.

### ARVAN-CANDIDATE-01.3a · Staging account override handoff

**Status** review · **Baseline** `c87b211` on
`deploy/arvan-100users-candidate`, deployed with the offline worker
`sha256:9d252a748ecb83a3d02a03a4076974839eda818ce6e9b518ab6aaf144b3a8d3e`.
Same Module 05, 06, and 14 boundaries and release overlay as 01.3.

**Implemented.** `apps/web/app/api/auth/callback/route.ts` now validates
and retains the at-most-two SHA-256 account labels returned by trusted
Bootstrap when creating the private alias. This corrects the live exemption
check, which showed that the original callback parsed the pending session
while omitting those labels. The underlying signed session verifier,
admission role, and Bootstrap proof stay the same.

**Tested.** `TMPDIR=/tmp npm --prefix apps/web test` passed 140 tests.
`cd apps/web && npm run typecheck && npm run build` passed. The 01.3 release
passed 51 tests (one skipped) in the pinned Linux security and mTLS suite.
Remaining live evidence is the exemption recheck after replacing Web and
completion of the authorized test1 conversation and cache requests.
Supervisor acceptance is separate.

## ARVAN-CANDIDATE-01.4 · Full-pane advisor chat and social routing

**Status** review · **Implemented** source below · **Tested** local/pinned
checks below · **Accepted** pending supervisor review of live evidence.

**Baseline.** Observed `RAG_finance_app` on
`deploy/arvan-100users-candidate` at
`f877e10aa8ad678952df2f603f9cf4d71de318ed`. The existing NB23 engine, worker
input pins, C028/C340 Gateway controls, and 011 claim boundary are reused.

**Roadmap.** Module 10 activities 2, 4 and 5
(`P3M10-A02/A04/A05`, intent, grounded synthesis and citations),
Module 14 activities 3, 5 and 9–12 (`P3M14-A03/A05/A09/A10/A11/A12`,
responsive chat and evidence), and Module 18 activities 1 and 9
(`P3M18-A01/A09`, offline worker and release). See
[modular roadmap](../../references/phase2/roadmaps/RAG_finance_phase3_modular_execution_plan.md).
`P3OP06-R01/R09` remain operational overlays.

**Implemented paths and decisions.**

- `apps/web/app/history/history.css` and `apps/web/src/ui/product-chat.tsx`
  separate the full-width scrollport from the centered reading column.
  Auto-scroll is tied to user Send or first observation of a completed
  reply when already near the bottom. Apply the blue/yellow advisor palette
  and keep the header to the toggle and active title.
- `apps/web/app/layout.tsx`, `apps/web/app/login/route.ts`,
  `apps/web/app/account/page.tsx`, and `apps/web/src/history/client.ts`
  rebrand page titles and parse the separate, claim-free conversational
  result shape. Existing grounded result and quote validation is retained.
- `src/phase3/rag_runtime/arvan_live_dispatch.py` uses a bounded whole-prompt
  recognizer with a fixed Persian response for pure social turns. Replies
  use the existing durable owner/conversation store after the Send commit,
  and bypass CPU retrieval, Gateway and cache. Mixed financial prompts
  retain the grounded route. `infra/nb23-v4/arvan_gateway.py` adds advisory
  tone within the pinned synthesis overlay. The change invalidates old
  cached prompt outputs without editing the verified engine bytes.
- `tests/phase3/api/test_arvan_turn_policy.py` and
  `tests/phase3/ui/arvan-live-dispatch.test.mjs` cover router inclusion and
  exclusion, durable conversational projection, and provider/cache bypass.

**Checks.** `TMPDIR=/tmp npm --prefix apps/web test` passed 141.
`cd apps/web && npm run typecheck && npm run build` passed with existing
Turbopack tracing warnings. Mac focused API suite
`python -m pytest -q tests/phase3/api --ignore=tests/phase3/api/test_staging_private_asgi.py`
passed 233 (10 skipped). The isolated Arvan pinned-runtime private-ASGI,
Bootstrap, Service Proof, Arvan dispatch/policy and real network mTLS suite
passed 63 (one skipped). See the test paths above for the focused regressions.

**Open evidence.** Deploy the worker offline because the gateway prompt
changed. Live checks cover one approved greeting and responsive/pending-scroll
behavior. No additional paid grounded financial Send or Module 00/01 Gate is
asserted.

## SPEC-V02-5C memory, cache and History UX checkpoint

- **Subtask SPEC-V02-5C-CORE.** Module 10 activities 2, 4 and 5 (`P3M10-A02/A04/A05`), Module 14 activities 3, 5 and 9–12 (`P3M14-A03/A05/A09/A10/A11/A12`).
- **Baseline.** `RAG_finance_app` branch `phase3/completion`, observed local starting HEAD `fcab7a614e0298aa7a31fcd3c377ddd4808941f1`. Existing cache version, engine pin, Product DTO and 012 remain the inputs. Read-only Arvan telemetry informed the diagnostic, without per-question attribution.
- **Implemented.** `apps/api/product_session_api.py`, `src/phase3/rag_runtime/arvan_live_dispatch.py`, `src/phase3/rag_runtime/arvan_turn_policy.py`, `apps/web/src/history/client.ts`, `apps/web/src/ui/answer-visibility.ts`, `apps/web/src/ui/product-chat.tsx`, `apps/web/app/history/history.css`, `tests/phase3/api/test_arvan_turn_policy.py`, `tests/phase3/ui/arvan-live-dispatch.test.mjs`, `tests/phase3/integration/ui/history_accessibility_browser.mjs`, `tests/phase3/integration/ui/product_chat_browser.py` and the [mission report](../../docs/reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md).
- **Decision.** Use a bounded local rewrite for a dependent prompt. Keep standalone retrieval independent of private conversation history so shared-cache results cannot inherit it. Preserve review reason in technical telemetry and publish a generic temporary error.
- **Tested locally.** `python3 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` (26) and `-p test_response_cache_migration.py` (4). `python3 -B -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_turn_policy.py` (38), `TMPDIR=/tmp npm test` (152), `npm run typecheck`, `npm run lint`, `npm run build` and `git diff --check` passed. The cache-write fixture initially raced the generation thread and expected the old log shape. Explicit completion signalling and assertions for the updated event shape fixed the failures.
- **Review and dependencies.** CI and live evidence pending at this checkpoint. The standard deployment rewrites an Nginx file with mode 0600, so that operation needs reconciliation with the explicit 0600 restriction. Supervisor and real-browser owner acceptance remain separate.

### SPEC-V02-5C-CORE gate ledger update

- **Input.** Same `P3M10-A02/A04/A05` and `P3M14-A03/A05/A09/A10/A11/A12` mapping. Starting code commit `2604a4451a36c3eabf21764ce459d54c23739531`.
- **Implemented.** `apps/api/product_session_api.py` now persists the public failure projection after final rejection, leaving detailed reasons in technical telemetry. `docs/BUGS_AND_FIXES.md` records 5B acceptance evidence and 5C fixes/open queue. The [5C report](../../docs/reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md) records the first CI run and read-only baseline.
- **Tested.** `python3 -B -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_turn_policy.py` passed (38). `git diff --check` passed. `rg -F -l --no-ignore` in the built client static files found zero old review-message matches. Read-only Arvan baseline found five active services, a 0600 Nginx include and 58/58 unexpired cache records.
- **Accepted.** Supervisor and real-browser acceptance remain pending. Final CI and deployment evidence will be evaluated against the final code SHA. The remaining Arvan operation requires explicit reconciliation of the protected Nginx include rule.

### SPEC-V02-5C-CORE response-body interruption checkpoint

- **Input.** Same `P3M14-A03/A05/A09/A10/A11/A12` mapping. Starting SHA `b03bf824d523aa58bad252503a86a592a6c13c7c`.
- **Implemented.** `apps/web/src/history/client.ts` treats interruption while reading a JSON response body as a transient transport failure. A syntax error remains invalid. Added the regression to `tests/phase3/ui/arvan-live-dispatch.test.mjs` and linked the result in the [5C report](../../docs/reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md).
- **Tested.** `TMPDIR=/tmp npm test` (153), `npm run typecheck`, `npm run lint`, `npm run build` and `git diff --check` passed. The build again emitted the existing tracing warnings.
- **Accepted.** Supervisor acceptance and live evidence remain separate. The 0600 deployment dependency is unchanged.

### SPEC-V02-5C-CORE live rollout and evidence checkpoint

- **Subtask and baseline.** `SPEC-V02-5C-CORE` for `P3M10-A02/A04/A05` and `P3M14-A03/A05/A09/A10/A11/A12`, plus Module 18 operational rollout `P3M18-A09`. Starting and deployed executable SHA `fe3306663852863a56cb3f82637f267ca1c23a7a` on `phase3/completion`. Owner explicitly approved standard replacement of the 0600 Nginx include. No migration, session policy or engine pin changed.
- **Implemented.** Released seven executable files from the verified hash. This checkpoint updates only `docs/reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md`, `docs/BUGS_AND_FIXES.md` and this mission file.
- **Tested.** [CI #46584214443](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46584214443) matched the deployed SHA, 7/7 PASS and Trivy 0 Critical / 0 High for both images. `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` returned 0. Independent readings confirmed 5/5 services, 100/100 public HTTP 200, #143, both 0600 files, the engine and INT8 checks, and 58/58 original cache keys. Live Chrome and one synthetic account verified the real request and retry matrix. [Evidence](../../docs/reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md)
- **Failures and dependencies.** The exact standalone debt question was already cached. Both live requests hit, and a live write for that question was not observed. The first contextual answer passed and the second remained a technical failure after one quote repair. BUG-37 records the gap. Cleanup verified Keycloak 404 and Product data removal. Supervisor and owner acceptance remain separate.

## SPEC-V02-6A auth and active sessions checkpoint

- **Subtask SPEC-V02-6A-CORE.** Module 05 activities 4, 8 and 10 (`P3M05-A04/A08/A10`), Module 06 activity 3 (`P3M06-A03`), Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 18 activity 9 (`P3M18-A09`).
- **Baseline.** `RAG_finance_app` branch `phase3/completion`, `f188cefa1bb44ccc664860b940f3237491e08bd7`. Official stable annotated tag was pushed and its peeled remote SHA confirmed before edits. The first push's zsh refspec interpretation failed and a literal refspec recovered it. The ignored operational folder remained untracked.
- **Implemented.** Auth entry, callback, signed Product client and session route under `apps/web`; private session endpoint in `apps/api/product_session_api.py`; OIDC claim extraction and a dedicated revoker under `src/phase3/auth`; additive 013 UP/DOWN migrations; native sessions dialog; realm Remember Me configuration and direct-login deployment smoke; isolated tests, workflow witnesses and [report](../../docs/reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md). Exact paths are recorded in the associated Git change.
- **Decision.** Product session IDs are random UUIDs independent of verifiers. No IdP ID is included in public JSON. Never delete an IdP session still shared by a surviving active Product session. Use a dedicated credential and preserve retry state after Product COMMIT. Preserve 012, existing logout POST protection and the frozen model/cache.
- **Tested.** `TMPDIR=/tmp npm test`, `npm run typecheck`, `npm run lint`, `npm run build`, `git diff --check`, `bash -n` on deployment and realm scripts, Python device revocation/bootstrap/service proof unittest suites and turn-policy pytest. CI provides PostgreSQL and browser execution.
- **Dependencies and acceptance.** Read-only Arvan check confirmed the scoped IdP service credential is absent. Live migration and 0600 replacement approval, service credential provisioning, Firefox and owner acceptance remain separate from this code batch.

### SPEC-V02-6A-CORE isolated CI repair

- **Input.** Same `P3M05-A04/A08/A10`, `P3M06-A03`, `P3M14-A03/A05` and `P3M18-A09`. Starting SHA `80eddac3aeb9682afb22e938ada2aacd590362e6`.
- **Implemented.** `infra/postgres/migrations/013_active_session_management.up.sql` separates read admission from exclusive update intent. `tests/phase3/api/active_session_management_013.sql` mirrors the signed Product bridge in the isolated PG16 fixture and checks direct table access is unavailable. Updated the new migration pin in `.github/workflows/phase3-isolated-evidence.yml`, `docs/BUGS_AND_FIXES.md` and the [6A report](../../docs/reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md).
- **Tests and errors.** [Initial CI #46595170938](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46595170938) reported `permission denied for schema auth_l1` in the PG16 rollback fixture. The fixture correction does not change deployed grants. `git diff --check` passed. Firefox baseline had 2/2 writable fields after recovering the local BiDi handshake. No credential was submitted.
- **Accepted.** Delivery CI and live deployment remain separate. Arvan's credential and live migration/0600 approvals remain outstanding.

### SPEC-V02-6A-CORE isolated gate evidence

- **Input.** Same `P3M05-A04/A08/A10`, `P3M06-A03`, `P3M14-A03/A05` and `P3M18-A09`. Starting code SHA `60501f03f357ef6975ea80948fcbe607fdc02cdf`.
- **Implemented.** Evidence only in `docs/reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md` and this mission file.
- **Tested.** [CI #46595669496](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46595669496) 7/7 PASS, including both PostgreSQL jobs, all three browsers and the existing signed Keycloak journey. API and Web Trivy 0 Critical / 0 High. `git diff --check` passed. No live gate was run for 6A.
- **Dependencies.** Live 013 and 0600 operations, dedicated IdP revocation credential and the designated-account test remain pending. Supervisor acceptance remains separate.

### SPEC-V02-6A-CORE live authorization and privilege review

- **Subtask and input.** `SPEC-V02-6A-CORE`, Module 05 activities 4, 8 and 10 (`P3M05-A04/A08/A10`) and Module 18 activity 9 (`P3M18-A09`). Starting SHA `a0fd4be7b12e82b1fc203f6ab4c9afad615c4792`. Owner approved live 013 and the standard 0600 proof replacement.
- **Implemented.** Evidence only in `docs/reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md` and this mission file. No live writes.
- **Tested.** [CI #46596149524](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46596149524) matches source and passed 7/7 with 0 Critical / 0 High for both images. Read-only Arvan probes established version 26.8.2, availability of the admin input, absence of the scoped revoker, 5/5 active services, correct engine and proof metadata and 63 unexpired cache rows. The tagged upstream Keycloak source verifies the exact permission dependency.
- **Decision and dependency.** The Admin API's Realm user-management grant exceeds session-only authority. The owner's decision on the permission boundary is required before provisioning and rollout. The designated-account test and live acceptance remain separate.

### SPEC-V02-6A-HOTFIX auth and browser checkpoint

- **Subtask and baseline.** `SPEC-V02-6A-HOTFIX`. Module 05 activities 4, 8 and 10 (`P3M05-A04/A08/A10`), Module 06 activity 3 (`P3M06-A03`), and Module 18 activity 9 (`P3M18-A09`). RAG_finance_app, `phase3/completion`, baseline `3cf44e703da4bc694991ec1f87c690c11bc32873` with deployed code `b863e6b`. Initial hotfix files are recorded in `5b4d0fe25f48e760c76f5b0f3d6f20ca9bd457e6`.
- **Implemented.** This checkpoint changes `apps/web/src/ui/product-chat.tsx`, `docs/reports/SPEC-V02-6A-HOTFIX-REPORT.md` and this mission file. Native modal keyboard handling takes precedence over the existing mobile drawer when a dialog is open.
- **Tested and errors.** `git diff --check` and `npm run typecheck` passed. [CI #46802922278](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46802922278) reported a Chromium timeout reopening the logout dialog after Escape closed the drawer. The updated browser check runs on the next CI.
- **Dependencies and acceptance.** Owner authorized standard Nginx regeneration with mode and integrity checks. Deployment and live session acceptance are pending green CI and operational proof. [Hotfix report](../../docs/reports/SPEC-V02-6A-HOTFIX-REPORT.md).

### SPEC-V02-6A-HOTFIX rollout and recovery evidence

- **Subtask and baseline.** `SPEC-V02-6A-HOTFIX`, Module 05 activities 4, 8 and 10 (`P3M05-A04/A08/A10`), Module 06 activity 3 (`P3M06-A03`), and Module 18 activity 9 (`P3M18-A09`). RAG_finance_app branch `phase3/completion`; starting HEAD `3cf44e703da4bc694991ec1f87c690c11bc32873`, release `d404eee9c6fdb1c77130a469fe015cb786308a4d`, pre-rollout executable `b863e6b`.
- **Implemented.** This checkpoint records evidence in `docs/reports/SPEC-V02-6A-HOTFIX-REPORT.md`, `docs/BUGS_AND_FIXES.md` and this mission file. Executed the approved standard rollout and restored the prior executable after live authentication failed.
- **Tested and errors.** [Release CI #46803335224](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46803335224) passed 7/7 and both image scans had zero Critical/High. Standard deployment and independent mTLS passed, 100/100 public HTTP requests returned 200, and all 63 SQLite keys survived. The live temporary account returned 401 on the authenticated endpoint. A second disposable OIDC exchange showed that the signed claim, token reply and callback carry the same 24-character session identifier, which matched the active Keycloak record but failed UUID validation. Real Chrome and Firefox confirmed the form controls and help disclosure, while invalid-field icon rendering remained unresolved. [Numeric evidence and method](../../docs/reports/SPEC-V02-6A-HOTFIX-REPORT.md).
- **Recovery and dependencies.** Standard rollback returned exit zero with five active services and 63/63 cache keys. Temporary-account post-rollback form/page/session API checks returned 200/200/200. Keycloak deletion and Product cleanup were confirmed. Supporting the live IdP format requires an additive database migration and matching Auth changes. Live acceptance and supervisor approval remain open.

### SPEC-V02-6A-HOTFIX-2 opaque session identifiers

- **Subtask and baseline.** Module 05 activities 4, 8 and 10 (`P3M05-A04/A08/A10`), Module 06 activity 3 (`P3M06-A03`), Module 18 activity 9 (`P3M18-A09`). RAG_finance_app branch `phase3/completion`, starting HEAD `bce41c4dd1bf9e8aff0edf1619c649381741e685`, live executable `b863e6b`. The owner approved migration 014 and redeployment.
- **Implemented.** Auth and device revocation validation, BFF registration receipt, migration 014 and SQL fixtures, CI populated/restore checks, and login error stylesheet. Exact paths are in the associated Git change and [report](../../docs/reports/SPEC-V02-6A-HOTFIX-2-REPORT.md).
- **Decision.** Preserve UUID public device IDs and historical migrations. Convert only internal IdP identifiers to bounded case-sensitive text. Guard downgrade from losing opaque bindings.
- **Test and acceptance.** Local syntax, type and Web checks are separate from CI, live matrix and supervisor acceptance. Awaiting all required CI and live checks.

- **CI correction.** On code `4c196296091b8072959f3bc61b3d4016390d776b`, PG16 rejected the fixture assertion because its designated short value had the allowed minimum length. Replaced it with a seven-character fixture and made the SQL length and character tests explicit. Changed the 014 UP migration, its SQL fixture, this mission file and the hotfix report. No live migration executed. [CI #46805728949](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46805728949).

- **Live browser correction.** On code `a24d412d0506f4e15691f4b7e3d5ac06ae8e89bb`, CI passed 7/7 and the authorized 014 rollout succeeded. The live API proof exercised two opaque IDs, single revocation and direct logout. Browser screenshots found a visible PatternFly overlay and invalid computed position in the first CSS version. Replaced the stylesheet with `infra/arvan-staging/themes/moshaver-mali/login/resources/css/field-errors-v2.css`, updated its theme reference and added computed position/visibility assertions in `tests/phase3/integration/ui/sidebar_logout_browser.mjs`. This ledger and the hotfix report carry the evidence. Re-check of this correction and live observer acceptance remain pending.

- **Final evidence.** Code `f83724d0bf2b9fbcef487100d9c241aa79a70027` passed [CI #46806802138](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46806802138) with 7/7 and zero Critical/High findings in both images. The first Firefox runner stalled at browser install and the unfinished job passed on retry. The standard Arvan redeploy preserved 014, protected file hashes and 63/63 cache keys. Five services, 100/100 public HTTP requests, the private mTLS check and the logout gate passed. Real Chrome device and logout tests and live Chrome/Firefox form geometry passed. Updated paths in this evidence commit are `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-6A-HOTFIX-2-REPORT.md` and this mission file. The report records the commands, numeric evidence, account cleanup, witness timing corrections and remaining owner acceptance. [Final report](../../docs/reports/SPEC-V02-6A-HOTFIX-2-REPORT.md).

### SPEC-V02-6B CP-1 soft-delete checkpoint

- **Subtask and baseline.** `SPEC-V02-6B-CP1`, Module 04 activity 8 (`P3M04-A08`) and Module 15 activity 4 (`P3M15-A04`). RAG_finance_app branch `phase3/completion`, starting SHA `6cbb972d91f8ff2b8296ceffc457d065b9ac073d` and annotated stable tag `v0.2.5-arvan-100users-stable`.
- **Implemented.** `infra/postgres/migrations/015_conversation_soft_delete.{up,down}.sql` adds the deletion timestamp, owner index and state-transition trigger. `src/phase3/storage/postgres/repository.py` and `apps/api/product_session_api.py` implement the owner-scoped mutation and retain read/send fencing. `apps/web/src/history/proxy.ts` and `apps/web/src/auth/server/product-session.ts` enforce same-origin CSRF and signed forwarding. Checks live in `tests/phase3/api/conversation_soft_delete_015.sql`, `tests/phase3/api/test_conversation_soft_delete.py`, `tests/phase3/ui/auth_bootstrap_010.test.mjs` and `.github/workflows/phase3-isolated-evidence.yml`.
- **Decision.** Reuse the RLS owner column `owner_id` and existing `deletion_requested` state. Send and soft-delete lock the same conversation row. Rollback removes 015's schema additions while preserving tombstone state and retained data.
- **Tested.** `TMPDIR=/tmp CI=true node --experimental-strip-types --test tests/phase3/ui/auth_bootstrap_010.test.mjs tests/phase3/ui/history-proxy.test.mjs` passed 20 tests. `npm run typecheck`, `npm run lint` and `git diff --check` passed. `python3.13 -B -m unittest discover -s tests/phase3/api -p test_conversation_soft_delete.py` passed 4 tests from a disposable source copy on Arvan. A disposable network-disabled PG17 cluster ran 001 UP, 015 UP, the SQL fixture and 015 DOWN with `psql -X -v ON_ERROR_STOP=1`. A pre-down tombstone survived and the timestamp column was removed.
- **Open and acceptance.** No PG16 binary or cached PG16 image was available. PG16 upgrade/rollback and populated/restore checks and PG17 CI checks are wired for the CP-4 push. No live database migration or deployment occurred. CP-2 and supervisor acceptance remain separate.

### SPEC-V02-6B CP-2 conversation sidebar

- **Subtask and baseline.** Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). Started on `phase3/completion` at `c6421e8f08a6b5cab7e9853a70c6adbd8d65f34f`.
- **Implemented.** `apps/web/src/ui/product-chat.tsx`, `apps/web/app/history/history.css` and `apps/web/src/history/client.ts` add explicit arrow controls, 20-item sidebar pagination and the CSRF-protected soft-delete confirmation. Updated the History client and three existing browser fixtures for the 20-item request and manual mobile sidebar behavior.
- **Tested.** `TMPDIR=/tmp CI=true node --experimental-strip-types --test tests/phase3/ui/history-client.test.mjs tests/phase3/ui/product-chat-client.test.mjs` passed 68 tests. Browser CI and live proof remain part of CP-4. CP-3 follows separately.

### SPEC-V02-6B CP-3 request stopping and cold polling

- **Subtask and baseline.** Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 10 activities 2 and 4 (`P3M10-A02/A04`). Started on `phase3/completion` at CP-2 `23c6cbd`, following CP-1 `c6421e8`.
- **Implemented.** `apps/web/src/ui/product-chat.tsx` stops request-scoped reads and Send, drops stale POST/GET completions and restores composer focus. `apps/web/src/history/{client,proxy}.ts`, `apps/web/src/auth/server/product-session.ts`, `apps/api/product_session_api.py` and `src/phase3/rag_runtime/arvan_live_dispatch.py` sign, bind and record user cancellation. Durable pending status masks a cold result lookup miss until a terminal status exists. `apps/web/app/history/history.css` and the chat view distinguish neutral no-answer from retryable technical results.
- **Tested.** `npm run typecheck`, `npm run lint`, `TMPDIR=/tmp CI=true npm test` and `git diff --check` passed. Disposable Python runtime passed `test_live_cancel.py` (3) and `test_conversation_soft_delete.py` (4). Added the stop/late-read regression to the existing Playwright fixture plus an AbortSignal unit test.
- **Decision and remaining work.** Browser cancellation immediately ends visible work. A separately authenticated command marks the correlated DB attempt and signals the in-process worker. An upstream provider request already in progress may still finish; cancellation fences the result rather than assuming transport interruption. Full CI and live CP-4 remain pending.

- **CP-3/CP-4 CI correction.** On `60baab214e8a26493aeaa0b4a93c80aeb5121f7a`, six of seven checks passed, including PG16 and PG17. Chromium's Playwright install stalled on two runners. The existing Chromium fixtures support an explicit executable, so the workflow now selects the Ubuntu runner's installed Chromium-based Chrome when present. Firefox and WebKit retain their pinned Playwright install. Review also caught a missing distinct cancellation telemetry status. Updated `.github/workflows/phase3-isolated-evidence.yml`, `src/phase3/rag_runtime/attempt_telemetry.py` and `src/phase3/rag_runtime/arvan_live_dispatch.py`. Recheck pending. [Initial CI #46814676636](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46814676636).

- **CP-4 rollout correction.** `7a89ad85693a8bf8cb42d21640ea94d2e01ef023` passed [CI #46815827747](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46815827747), 7/7 and both image scans 0 High/Critical. Applied 015 and deployed successfully with 63/63 cache keys. Live Chrome confirmed two-row pagination and manual selection but soft-delete returned 422 because Next exposes a stream for a zero-byte POST. Changed `apps/web/src/history/{bounded-body,proxy}.ts` and tests `tests/phase3/ui/history-proxy.test.mjs`, `tests/phase3/integration/ui/sidebar_logout_browser.mjs`. Zero-byte streams are accepted, all nonempty bodies remain rejected, and CSRF runs first. Targeted Node suite (21) and typecheck passed. Retest and redeployment pending.

- **Fixture contract check.** Matched the isolated Product peer assertion in `tests/phase3/integration/ui/sidebar_logout_browser.mjs` to the existing `BFF-Assertion` scheme used by the signed BFF transport. Syntax and diff checks passed. Starting SHA `45ba2dfb91261719d0674450e5dee21986a8d31f`; no change to deployed authentication.

- **CP-4 live RLS correction.** On `a94ba67d596b459958df46d289bcb5bd420981a2`, [CI #46816833578](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46816833578) passed 7/7 and both scans passed. The POST forwarded but returned 404 on an owned row. `src/phase3/storage/postgres/repository.py` now applies the verified owner RLS scope before the UPDATE. `apps/web/src/ui/product-chat.tsx` retains error feedback on a non-success response and revalidates the list on 404. `tests/phase3/api/test_conversation_soft_delete.py` asserts scope-before-write. The actual repository mutation passed owner/foreign checks under `SET ROLE history_app` in disposable PG17 and all four targeted Python tests passed. Web typecheck and lint passed. The failed witness's disposable account was deleted, and the uniquely identified synthetic cache entry and disposable answer were removed, restoring the 63-key baseline. Recheck pending.

### SPEC-V02-6B CP-4 pagination replay

- **Subtask and baseline.** `SPEC-V02-6B-CP4-PAGING`, Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). RAG_finance_app, `phase3/completion`, local and origin SHA `36e40070b8e37aed1168936902f3e5697a0fa28b`, Product v1 and the existing disposable `/tmp/rag-6b-browser{,-fixture}.py` witnesses.
- **Implemented.** Added a signed API regression in `tests/phase3/integration/api/test_product_session_011.py` for a 20-item first page, second page without duplicates, rejection of a cursor from another owner, and Product v1 response validation.
- **Tested.** `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py` passed 17 tests. In-memory compilation and `git diff --check` passed. `python3 -B -m unittest discover -s tests/phase3/integration/api -p test_product_session_011.py` stopped at import because the local environment lacks `jwt`. The test also requires the isolated Keycloak/PostgreSQL CI fixture. [CI #46817903344](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46817903344) passed 7/7 on the starting SHA, with Trivy 0 High and 0 Critical for API and Web. The pending regression is outside that run.
- **Live pagination evidence.** The current API process's cursor configuration passed validation. A rollback-only Arvan PostgreSQL probe under `history_app` inserted 21 disposable conversations with the witness's ID and title shape. The deployed handler returned HTTP 200 with all 21 at limit 100 and HTTP 200 with 20, `has_more=true` and a 378-character cursor at limit 20. A browser replay halted before inference and confirmed 20→22 with scroll delta 0. First-page HTTP 200 correlates to request `4dbf83b0808e416d9f88996d57202ac6`. A separate inference-free replay also verified manual sidebar control, soft delete HTTP 200, read/send HTTP 404/404, retained DB rows 1/1, and direct logout 405 / 303 → 200. Both disposable browser runs verified Keycloak DELETE 204 / GET 404, zero Product/SQLite rows and alias removal.
- **Current service checks.** The existing `/tmp/rag-6b-health.sh` probe reported 100/100 HTTP 200 across login and capabilities, private mTLS, 012–015 schema witnesses, credential mount 0440, active INT8 model file and Gemini model configuration. Read-only checks confirmed five active services, the pinned engine digest and owner/mode, protected Nginx and credential source files root:0600, zero matching temporary files, and 63 current unique SQLite keys. No before/after key intersection was measured during this checkpoint. The offline `/tmp/rag-6b-worker-proof.sh` probe measured `fresh_reranker_pairs=100`. These checks describe the current deployment.
- **Decision and remaining work.** Historical journal events confirm list HTTP 503 but omit the failing exception or response code. The current replay passes. Keep the historical root cause open and retain the current production cursor implementation until there is evidence for a patch. Full live model-backed execution was rejected by automatic approval review. Stop/Cancel, cold polling and neutral `NO_ANSWER` remain unverified live. No new deployment or final closure. Supervisor acceptance remains pending.

### SPEC-V02-6B CP-4 live gate and closeout

- **Subtask and baseline.** `SPEC-V02-6B-CP4-CLOSE`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`), and Module 15 activity 4 (`P3M15-A04`). Starting and deployed SHA `36e40070b8e37aed1168936902f3e5697a0fa28b` on `phase3/completion`, Product v1, migration 015 and the Arvan Chromium fixture.
- **Implemented.** Added the signed pagination regression in `tests/phase3/integration/api/test_product_session_011.py`. Closed five tracked 6B issues in `docs/BUGS_AND_FIXES.md` and recorded the live evidence in [the 6B report](../../docs/reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md). The temporary witness acquires a fresh Keycloak admin grant before cleanup and keeps the fixture SSH channel active.
- **Tested.** `python3 -B /tmp/rag-6b-browser.py` exited 0 with pagination 20→22, soft delete and database retention, base answer, Stop and worker cancellation, cold polling, neutral NO_ANSWER, direct logout and scoped cleanup. Read-only SQLite key-set SHA-256 matched before and after the final run, with 63/63 keys and no test1 operation. Local `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py` passed 17 tests. `git diff --check` passed. The signed integration suite requires the hosted PostgreSQL/Keycloak setup and local import failed on missing `jwt`.
- **Failures and recheck.** The first full run completed product checks but the fixture reused an expired 60-second grant. The second fixture channel closed during the long wait. Both disposable accounts were cleaned and verified separately. The third run confirmed cleanup but hit the browser's 340-second wait. The fourth run completed every witness check and its own cleanup. It observed a correctly presented terminal technical error at 171.66 seconds; the first run separately observed READY/ANSWER at 44.59 seconds.
- **Decision and approval.** Owner explicitly approved model-backed live execution and disposable cleanup. The historical 503 did not reproduce across the live runs, and its internal cause remains open. Production cursor code and the deployed release were retained. No Module 00/01 Gate claim.
- **CI fixture correction.** On `6dc50ddded277078daf9a0bc0f84c38c2a29de13`, the signed regression returned 401 on its baseline request. The test helper signed the URL separator `?`, which is absent from ASGI `query_string`. Updated `tests/phase3/integration/api/test_product_session_011.py` to sign the same raw bytes as the existing signed status witness. This is a test-only fix. Python syntax, the 17 local History contract tests and `git diff --check` passed. Full CI recheck pending. [CI #46948860203](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46948860203)

### SPEC-V02-6B sidebar and deletion UI

- **Subtask and baseline.** `SPEC-V02-6B-CP5-SIDEBAR`, Module 04 activity 8 (`P3M04-A08`), Module 14 activities 3 and 5 (`P3M14-A03/A05`), and Module 15 activity 4 (`P3M15-A04`). RAG_finance_app on `phase3/completion`, local and origin starting SHA `4c73d5588299ae9ed80836e51f176514ea19f50f`, existing Product v1 History fixtures and isolated authenticated logout fixture. The preceding signed pagination correction passed [CI #46950730268](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46950730268).
- **Implemented.** `apps/web/src/ui/product-chat.tsx` and `apps/web/app/history/history.css` replace the row delete icon with an RTL action menu opened by right click, keyboard or a 500 ms touch hold. The list disclosure includes Load More and defaults to expanded. The action reuses the existing confirmation and selected-conversation focus restoration. Updated `tests/phase3/ui/product-chat-client.test.mjs`, `tests/phase3/integration/ui/history_accessibility_browser.mjs`, `tests/phase3/integration/ui/sidebar_logout_browser.mjs`, and this checkpoint.
- **Decision.** The authenticated browser fixture exercises the menu, CSRF and real Next mutation transport. The loopback History fixture exercises disclosure and checks that the unauthenticated fixture cannot open the deletion menu.
- **Tested.** `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159/159), and `git diff --check` passed. The first Node run had six session-store failures under the macOS default temp path. The rerun used the existing CI temp path.
- **Review.** Hosted browser runs, all seven CI jobs, both Trivy scans and the authorized Arvan rollout checks are pending. Supervisor acceptance is pending separately.

### SPEC-V02-6C CP-0/CP-1 pilot stabilization

- **Subtask and baseline.** `SPEC-V02-6C-CP1`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`), Module 15 activity 4 (`P3M15-A04`). RAG_finance_app on `phase3/completion` at `d5f8a9ba2e57b36158975d3fe303ea50857ee398`, local and origin annotated 0.2.6 baseline, Product v1 and the pinned Arvan overlay.
- **Implemented.** `apps/api/product_session_api.py` retries one rolled-back list admission conflict and logs allowlisted diagnostics. `src/phase3/rag_runtime/arvan_live_dispatch.py` gives the existing quote repair evidence-first guidance. Updated `tests/phase3/api/test_live_cancel.py`, `tests/phase3/api/test_arvan_live_dispatch.py`, `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md` and this checkpoint.
- **Decision.** Exact historical quote payload was unavailable. Retain the strict quote verifier and the active cache namespace. PostgreSQL recorded concurrent updates in admission at the same second as both list 503s. Restrict retries to one rolled-back list admission transaction.
- **Tested and errors.** Arvan dispatch 27/27, History contract 17/17, Web Node 159/159, Web typecheck/lint/build and `git diff --check` passed. Local signed API and turn policy imports were blocked by missing psycopg and pytest. Commands, incident evidence and open cases are in the [6C report](../../docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md).
- **Review.** Hosted signed API suite, CI and Arvan rollout/live matrix remain pending. Supervisor acceptance is recorded separately.

### SPEC-V02-6C CP-2/CP-3/CP-4 release evidence

- **Subtask and baseline.** `SPEC-V02-6C-CLOSE`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`), and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` started this checkpoint at the deployed executable `e1df554bbfa9044e8f1879f85be561ddddaddbd4`. Product v1, the 0.2.6 pinned baseline, and an isolated Arvan Chrome test account were used.
- **Implemented.** `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md` and this checkpoint record the release witnesses and future BUG-43 menu. This evidence commit contains documentation.
- **Tested.** [Code CI #46978489501](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46978489501) passed 7/7 and Trivy 0 Critical / 0 High in both images. The standard Arvan script and read-only health probes passed 5/5 services, 100/100 public HTTP 200, #143, mTLS, existing 012–015, 0600/0440, INT8, 100 reranker pairs, Gemini-2.5-Flash-lite and 63/63 keys. The final temporary browser/API witness exited zero with 24/24 sequential cursor requests, 16/16 overlapping requests, two cited contextual answers, miss/write/hit, and exact 63-key restoration. Exact commands and witness results are in the [6C report](../../docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md).
- **Failures and decision.** Fixed the stale selector and used the signed History response as the model/cache witness after observing a rendered pending state despite a ready result. All temporary account cleanup checks passed. Browser Send readiness, historical BUG-05 and BUG-21 attribution, and supervisor acceptance remain open. The report commit CI is tracked by this branch history.

### SPEC-V02-6C Hotfix 1 UI reconciliation

- **Subtask and baseline.** `SPEC-V02-6C-HF1-UI`, Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` started at `d28ed35291502e1e72307fbbeacd0e321fc8a67f`. Used Product v1 History, prior 6C browser evidence and the existing accessibility fixture. Supervisor accepted the preceding backend, infrastructure and backlog scope.
- **Implemented.** `apps/web/src/ui/product-chat.tsx` reconciles a verified History READY result with the matching acknowledged attempt and clears its browser checkpoint. Poll recovery can consult History when the status path fails or stays pending. It can look beyond the first History page without expanding the visible pagination. `tests/phase3/integration/ui/history_accessibility_browser.mjs` covers an accepted Send with status HTTP 503 followed by a persisted cited answer, then the same recovery with NO_ANSWER. This checkpoint is the third changed path.
- **Decision.** Preserve the BFF contracts. Use the existing owner fence and exact conversation/message correlation. The prior live evidence establishes that History and attempt state diverged. It does not record the status request outcome.
- **Tested.** `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159/159), `node --check tests/phase3/integration/ui/history_accessibility_browser.mjs` and `git diff --check` passed. Hosted browser execution and live acceptance are pending.
- **Review.** Runtime rollout, browser live proof and supervisor acceptance follow CI. The stable tag remains under the supervisor's separate release command.

### SPEC-V02-6C Hotfix 1 live witness

- **Subtask and baseline.** `SPEC-V02-6C-HF1-LIVE`, Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` at deployed `ba1e252a9d0b26c41f3e2d0334b8498eb6317375`, Product v1, pinned 0.2.6 baseline and a disposable Chrome browser fixture.
- **Implemented.** `docs/BUGS_AND_FIXES.md` records BUG-44. `docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md` and this checkpoint record the code, deployment and live verification. This push carries documentation.
- **Tested.** [Code CI #46988391848](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46988391848) 7/7 with Trivy 0 Critical / 0 High in both images. Arvan deployment and protected health checks passed. The final browser command exited zero, with three cited replies, closed waiting/Stop, and Send enabled for the next draft. All disposable account cleanup checks passed and the cache key set exactly matched 63/63. See the [Hotfix 1 report](../../docs/reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md#hotfix-1--browser-send-reconciliation) for the commands and timings.
- **Decision and review.** No historical status transport evidence was available, so the fix addresses the proven state disagreement. The live fixture used a warm base to preserve the cache and did not interact with `test1`. Supervisor acceptance and release tag are separate.

### SPEC-V02-6D CP-1 sidebar actions

- **Subtask and baseline.** `SPEC-V02-6D-CP1`, Module 04 activity 8 (`P3M04-A08`), Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` and annotated stable tag `v0.2.7-arvan-100users-stable` at `39ad04e68625708001ce208a6616ed8aa258e791`. Used Product v1, signed History and migrations through 015.
- **Implemented.** Added `infra/postgres/migrations/016_conversation_sidebar.{up,down}.sql` and updated `src/phase3/storage/postgres/repository.py`, `apps/api/history_api.py`, `apps/api/product_session_api.py`, `apps/web/src/{auth/server/product-session.ts,history/client.ts,history/proxy.ts,ui/product-chat.tsx}`, `apps/web/app/history/history.css`, `tests/phase3/integration/{api/test_product_session_011.py,ui/sidebar_logout_browser.mjs}`, `.github/workflows/phase3-isolated-evidence.yml`, and this checkpoint.
- **Decision.** Existing Product v1 list callers retain their wire shape and cursor. The signed `view=active|archived` sidebar path binds its cursor to owner, view and limit, orders by pin/creation/ID, carries a creation watermark and reloads the cursor on a local reorder or move. The existing soft-delete endpoint remains the delete mechanism. 012 through 015 retain their pinned bytes.
- **Tested.** `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test`, `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py`, `node --check tests/phase3/integration/ui/sidebar_logout_browser.mjs`, and `git diff --check` passed. Hosted signed API, migration, browser and live gates are pending.
- **Review.** Deploy and apply 016 after CI. Live account cleanup, browser evidence and supervisor acceptance are separate.
- **CI fixture correction.** [First CI #47027432934](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47027432934) passed six jobs and both image severity gates. The new signed test sorted after the existing irreversible-in-fixture HTTPS callback switch and failed before API requests at OIDC login. Renamed the case to API011_05 in `tests/phase3/integration/api/test_product_session_011.py` so it uses the original callback before API011_99. Changed paths are that test and this checkpoint. `git diff --check` passed. Hosted recheck is pending.

### SPEC-V02-6D CP-2/CP-3/CP-4 release evidence

- **Subtask and baseline.** `SPEC-V02-6D-CLOSE`, Module 04 activity 8 (`P3M04-A08`), Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` at deployed `f656c0770edd60b7d25c6c73e1685103b835fa1a`, Product v1, migration 016 and a disposable Chrome browser fixture.
- **Implemented.** `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-6D-SIDEBAR-MENU-REPORT.md` and this checkpoint record BUG-43 and release evidence.
- **Tested.** [Code CI #47027880641](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47027880641) 7/7 and both image severity gates 0 Critical / 0 High. Migration 016 and Arvan deploy succeeded. Five services, 100/100 public HTTP 200, #143, 0600/0440, model profile and exact 63-key set were verified. The final live witness passed all four menu actions, 16/16 cursor reads, soft-deletion retention, composer focus and ready History recovery without reload. The account audit found zero residual 6D accounts. Commands and results are in the [6D report](../../docs/reports/SPEC-V02-6D-SIDEBAR-MENU-REPORT.md).
- **Failures, decision and review.** Re-ran the missing first fixture receipt and corrected the second harness's rename submission. Headless Chrome paused polling while hidden, then resumed and unlocked Send upon regaining visibility. The sidebar cursor is a current-view keyset, with independent concurrent reorders outside the live snapshot witness. `test1` was excluded by scope. Report CI and supervisor acceptance follow separately.

### SPEC-V02-6E CP-1 fast responses and account menu

- **Subtask and baseline.** `SPEC-V02-6E-CP1`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` started at `0179fafb49c31c9c52cdc4356401ad6dff1d0d76`, based on stable 0.2.8 at `e8bb5816ee85b2336bc5ed7509aa8d5261829f3a`. Used Product v1, pinned model and existing 016 sidebar contracts.
- **Implemented.** `src/phase3/rag_runtime/arvan_live_dispatch.py` extends the standalone fast route conservatively. `apps/web/src/history/client.ts` renders minute-scale busy guidance. `apps/web/src/ui/{active-sessions.tsx,product-chat.tsx}` group account actions and move archived dialogs into Settings. `apps/web/app/history/history.css` styles the footer and scroll lane. Tests changed in `tests/phase3/api/test_arvan_turn_policy.py`, `tests/phase3/ui/history-client.test.mjs`, and `tests/phase3/integration/ui/{history_accessibility_browser.mjs,sidebar_logout_browser.mjs,phase3_auth_demo.py}`. Registered BUG-48/49 in `docs/BUGS_AND_FIXES.md` and updated this checkpoint.
- **Decision.** Match complete standalone phrases, with financial and ambiguous mixed requests retaining retrieval. Keep signed admission, worker capacity, cache namespace and the machine-readable Retry-After hint. The user-facing copy avoids promises in seconds. Use separate archive loading state to preserve active pagination.
- **Tested.** `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159/159), dispatch unittest (27/27), targeted turn-policy pytest (20/20), browser script syntax, and `git diff --check` passed. Full signed API and cross-browser execution require hosted dependencies.
- **Review.** Hosted CI and live Arvan matrix pending. Supervisor acceptance remains separate.
- **CI fixture correction.** [Initial CI #47034975054](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47034975054) failed the three browser jobs because the busy fixture sent an incomplete Product error and the client correctly treated it as unknown. The fixture now uses the full Product v1 error. The BFF and History client accept bounded Retry-After seconds through 3600 so minute-scale hints survive the transport. Changed `apps/web/src/auth/server/product-session.ts`, `apps/web/src/history/client.ts`, `tests/phase3/integration/ui/history_accessibility_browser.mjs`, and this checkpoint. Node 159/159 passed after the client correction. Hosted recheck is pending.

### SPEC-V02-6E CP-2/CP-3/CP-4 release evidence

- **Subtask and baseline.** `SPEC-V02-6E-CLOSE`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`) and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` at deployed `f11cd06404827c065c53bae548e24023f194cdef`, stable 0.2.8, Product v1, pinned model and disposable Chrome fixture.
- **Implemented.** `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-6E-UX-FASTGATE-ACCOUNTMENU-REPORT.md` and this checkpoint record BUG-45/46/48/49 and the BUG-21 routing evidence. This push carries documentation.
- **Tested.** [Code CI #47035425700](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47035425700) passed 7/7 and both image severity gates 0 Critical / 0 High. Arvan passed 5/5 services, 100/100 public HTTP 200, #143, 0600/0440, 012–016, pinned worker and exact cache retention. The live browser fixture exited zero. Football rendered at 1.02 s, cited job at 1.45 s and fresh cited follow-up at 66.81 s. Menu, archive, scroll, cursor, Stop/Cancel, direct POST logout and disposable cleanup passed. [6E report](../../docs/reports/SPEC-V02-6E-UX-FASTGATE-ACCOUNTMENU-REPORT.md)
- **Decision and review.** Busy guidance used the real same-owner busy wire and an isolated browser replay. Cause of the older BUG-21 report remains open. Supervisor acceptance remains separate. Report CI follows on the documentation commit.

### SPEC-V02-8 CP-1 router, retry and account settings

- **Subtask and baseline.** `SPEC-V02-8-CP1`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activities 3 and 5 (`P3M14-A03/A05`), and Module 15 activity 4 (`P3M15-A04`). `phase3/completion` and stable 0.2.9 point to `acf13500b55bca98e0126fc1da30a89710645b18`. Reviewed and retained the supplied uncommitted dispatcher and turn-policy draft. Used Product v1, verified OIDC aliases and the 016 database schema.
- **Implemented.** `src/phase3/rag_runtime/arvan_live_dispatch.py` and `tests/phase3/api/test_arvan_turn_policy.py` retain the router/tone draft and tighten validation and financial fallback. `src/phase3/storage/postgres/repository.py`, `apps/api/product_session_api.py`, and `apps/web/src/{auth/server/product-session.ts,history/client.ts,history/proxy.ts}` bind Retry to its original owner message. `apps/web/app/history/{page.tsx,history.css}` and `apps/web/src/ui/{attempt-checkpoints.ts,product-chat.tsx}` implement the account/settings and in-place rendering. Updated `tests/phase3/integration/{api/test_product_session_011.py,ui/history_accessibility_browser.mjs,ui/sidebar_logout_browser.mjs}`, `docs/BUGS_AND_FIXES.md` and this checkpoint.
- **Decision.** Reuse the existing message through a separate signed Send receipt and pick the latest attempt for History. This avoids schema changes and duplicate messages. Keep the existing gateway bytes and cache namespace. The verified OIDC hint stays server-side while the bounded username claim reaches the UI. The Plan section describes pilot availability.
- **Tested.** Local Web typecheck, lint, build and Node 159/159, History contract 17/17, dispatch unittest 27/27, targeted turn-policy pytest and `git diff --check`. The first lint pass detected a ref-capturing render callback on an unmatched attempt, which was removed. Hosted CI and live proof are pending.
- **Review.** Deployment, exact cache preservation, live temporary-account cleanup and supervisor acceptance follow separately.

### SPEC-V02-8 deployment and browser evidence

- **Subtask and baseline.** `SPEC-V02-8-CP2-CP4`, `P3M04-A08`, `P3M10-A02/A04`, `P3M14-A03/A05` and `P3M15-A04` as identified in CP-1. Code CI and deployment use `aa33a9baeed510b5268b24d71e40b7775e9c7a68`; stable input is `acf13500b55bca98e0126fc1da30a89710645b18` on `phase3/completion`.
- **Implemented.** This documentation change records the deployed state in `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md` and this checkpoint.
- **Tested.** [Code CI #47063375855](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47063375855) was 7/7 with Trivy 0 Critical / 0 High for both images. Arvan deployment ran `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`; service count was 5/5, public HTTP 200 count 100/100, schema checks 012–016, modes 0600/0440, and live worker pairs 100. The disposable Chrome fixture verified account and settings, in-place Retry on one durable question, a cited fresh financial reply, and protected logout. Scoped cleanup was verified. [Full report](../../docs/reports/SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md)
- **Decision and remaining work.** Supervisor explicitly approved retaining all 64 SQLite keys after the preflight found one post-baseline row. Exact before/after set checks retained all 64 including 63/63 historical keys. The presidential query bypassed retrieval, but its browser render took 3.85–4.04 s against the under-3-second requirement. That criterion remains open. Supervisor acceptance and report CI are tracked separately.

### SPEC-V02-8 Polish account navigation and local scope

- **Subtask and baseline.** `SPEC-V02-8-POLISH`, `P3M04-A08`, `P3M10-A02/A04`, `P3M14-A03/A05` and `P3M15-A04`. Starting HEAD `1014ef18b45e59585602106758ea254136e52362` on `phase3/completion`. Product v1 and the existing 016 schema remain the inputs.
- **Implemented.** `apps/web/src/ui/product-chat.tsx`, `apps/web/app/history/history.css`, `apps/web/app/globals.css`, `apps/web/app/support/{page.tsx,issue-report.tsx}` separate account sections from Settings and use neutral wait copy. `src/phase3/rag_runtime/arvan_live_dispatch.py` classifies the exact standalone presidential question locally even when prior turns are present. `tests/phase3/{api/test_arvan_turn_policy.py,integration/ui/sidebar_logout_browser.mjs}` cover the changed entry points.
- **Decision.** The fully matched scope rule skips both remote classification and retrieval for the explicit nonfinancial question. Financial wording and context-dependent questions retain their existing handling. The support page prepares a downloadable report pending an official contact or ticket destination.
- **Checks and review.** Local Web typecheck, lint, Node and build, and the targeted Python turn-policy checks are recorded for this checkpoint. Hosted CI, deployment, live evidence and supervisor acceptance follow separately.

- **Polish evidence checkpoint.** Code `5f17c4d66fde789af702a403e7b4af9d1285d2a9` passed [CI #47076099747](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47076099747) 7/7 and both image gates 0 Critical / 0 High. The deployment staging preflight stopped before release writes at 66 observed SQLite rows. A read-only count identified 64 dated before the previous rollout, including the 63 historical keys, plus two newer rows. Live browser verification waits for the supervisor's decision. The report and bug ledger record that state.

- **Polish live evidence.** The supervisor approved the 66-key cache set. Deployed `5f17c4d66fde789af702a403e7b4af9d1285d2a9` with `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`. Verified 5/5 services, 100/100 public HTTP 200, migrations 012–016, modes 0600/0440, INT8, 100 fresh reranker pairs, Gemini-2.5-Flash-lite and #143. The designated account was outside scope. Disposable Chrome verified the Polish UI and showed the presidential query in 1.18 s fresh and 1.36 s with history, without remote routing or retrieval. Logout, scoped cleanup and exact 66/66 key retention (including 63/63 base) passed. This change records the result in the [Polish report](../../docs/reports/SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md#polish-follow-up), `docs/BUGS_AND_FIXES.md` and this checkpoint. The final report CI and supervisor acceptance are separate.

### SPEC-V02-9 CP-1 owner-scoped chat folders

- **Subtask and baseline.** `SPEC-V02-9-CP1`, Module 04 activity 8 (`P3M04-A08`), Module 10 activities 2 and 4 (`P3M10-A02/A04`), and Module 14 activities 3 and 5 (`P3M14-A03/A05`). Started from `9f1daad2ca82116798393e4d312245104691b1e8` on `phase3/completion`, pinned by stable tag v0.2.10. Reused the Product v1 signed History transport and 016 sidebar ordering.
- **Implemented.** Added the 017 up/down migration and isolated workflow coverage, folder repository operations, signed API endpoints and cursor scoping, BFF and History client transport, RTL folder list/dialogs, and signed integration and browser fixture coverage. Code paths are under `infra/postgres/migrations`, `apps/api`, `apps/web`, and `src/phase3/storage/postgres`.
- **Decision.** A composite foreign key and RLS fence folder IDs by owner. Deleting a folder clears only the conversation's folder reference. The global list and each folder have independent cursors. The archived view remains shared with the existing Settings flow.
- **Tested.** Local Web typecheck, lint, build and 159 Node tests with `TMPDIR=/tmp`, 17 targeted routing pytest cases, Python syntax compilation, and `git diff --check`. The first lint run caught a render-time ref read and effect scheduling, which were corrected. The real PostgreSQL and browser fixtures are hosted CI evidence.
- **Review.** The read-only Arvan preflight counted 72 cache entries, including 63 historical entries. Production rollout and browser acceptance remain pending while the supervisor resolves the expanded cache set.

### SPEC-V02-9 CP-2 through CP-4 rollout and live witness

- **Subtask and baseline.** `SPEC-V02-9-CP2-CP4` follows CP-1 under `P3M04-A08`, `P3M10-A02/A04` and `P3M14-A03/A05`. The deployed implementation is `12c22c26c2eda31e3f53470d54040540978f00e9` on `phase3/completion`; stable input remains v0.2.10 at `9f1daad`.
- **Implemented.** This documentation commit updates `docs/BUGS_AND_FIXES.md`, `docs/reports/SPEC-V02-9-CHAT-FOLDERS-REPORT.md` and this checkpoint. The deployed code remains the verified implementation commit.
- **Tested.** [Code CI #47189332642](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47189332642) passed 7/7 and both image gates 0 Critical / 0 High. Applied 017 as `history_migrator`, then ran `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`. Verified 5/5 services, 100/100 public HTTP 200, migrations 012–017, modes 0600/0440, INT8, 100 pairs, pinned Gemini Flash-lite and #143. Disposable Chrome passed the folder and regression matrices, logout and scoped cleanup. [Methods and results](../../docs/reports/SPEC-V02-9-CHAT-FOLDERS-REPORT.md)
- **Decision and review.** The supervisor authorized preserving all 72 preflight rows. Exact pre/post key-set comparisons confirmed 72/72 across deployment and browser testing. No independent list of the historic 63 keys was available, and the expiry-derived heuristic matched 62 immediately before this deploy. The designated account was outside test scope. The first browser runs exposed test-harness interaction and selector issues, and the corrected run passed. Final report CI and supervisor acceptance follow separately.

### Taskulu identity, abstention and answer style

- **Baseline and scope.** `SPEC-V02-9-TASKULU-IDENTITY-ABSTAIN`, Modules 10 and 14, `P3M10-A02/A04` and `P3M14-A03/A05`. Started at clean `0630752d91d6d3ad87b797cfbaf8b008e20d6da6` on `phase3/completion` in `RAG_finance_app`. Reused the existing staging result and producer JSON contracts and the mock routing and browser fixtures.
- **Implemented.** `src/phase3/rag_runtime/arvan_live_dispatch.py` matches standalone identity before finance cues and guides the producer toward supported definitions and practical coverage. `apps/web/src/ui/answer-visibility.ts` and `apps/web/src/ui/product-chat.tsx` share the Persian abstention copy. `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/api/test_arvan_turn_policy.py`, `tests/phase3/ui/product-chat-client.test.mjs` and `tests/phase3/integration/ui/history_accessibility_browser.mjs` cover those boundaries.
- **Decision.** Exact identity matching keeps mixed financial questions grounded. Evidence abstention retains its existing wire outcome and a separate technical failure message. Additional conceptual coverage requires citations for each supported claim. Existing reasoning checks still apply to claims and quotes.
- **Tested locally.** On Python 3.11.3, `python3.11 -B -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_staging_result_gate.py tests/phase3/api/test_arvan_turn_policy.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 86 tests and 80 subtests, with one environment-dependent test deselected. `TMPDIR=/tmp npm --prefix apps/web test` passed 160 after updating the obsolete abstention-copy assertion. TypeScript `--noEmit --incremental false` and `git diff --check` passed.
- **Review.** Hosted exact-SHA CI, rollout, post-deploy smoke, and supervisor acceptance are separate. The intended live checks use the existing private mTLS and public readiness endpoints without generating a paid answer.

### Taskulu step 1 — shared dialogs and response diagnostics

- **Baseline and scope.** `SPEC-V02-9-TASKULU-STEP1`, Module 10 result rendering and Module 14 chat/accessibility, `P3M10-A02/A04` and `P3M14-A03/A05`. Initial clean `b33f13d0bdd0ed6620603a8d53e407a38ea3b2ca` on `phase3/completion` in `RAG_finance_app`. Reused the pinned engine overlay, existing result contracts, and isolated UI and provider fixtures.
- **Implemented.** `apps/web/src/ui/{modal-shell,active-sessions,product-chat}.tsx` and `apps/web/app/history/history.css` share native dismissal and a left-aligned footer action. `apps/web/src/ui/response-display.ts` defines default-on build flags `NEXT_PUBLIC_SHOW_RESPONSE_TIMER` and `NEXT_PUBLIC_SHOW_CITATIONS`; rebuild with `false` or `0` to hide either. The UI times observed attempts without assigning a duration to historical results. `docs/PRODUCT_MANIFESTO.md` and `src/phase3/rag_runtime/product_manifesto.py` define identity and scope. `src/phase3/rag_runtime/{arvan_live_dispatch,provider_generation,attempt_telemetry}.py` and `infra/nb23-v4/arvan_gateway.py` distinguish response failures and repair a complete JSON fence before existing validation.
- **Decision and evidence.** A read-only count of the previous 24 hours in attempt telemetry recorded one `OUTPUT_NOT_VALID_JSON`, two `QUOTE_NOT_IN_REFERENCED_CHUNK`, one `RETURNED_MODEL_REVIEW`, one `LIVE_TIMEOUT` and one `NO_ANSWER`. No retained safe evidence associates the car-buying question with an individual event. Allowlisted review codes and opaque correlations are logged without payloads. Invalid citations or inline reasoning remain held; a valid abstention keeps its own result.
- **Tests.** Updated `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/api/test_arvan_turn_policy.py`, `tests/phase3/ui/response-display.test.mjs`, and `tests/phase3/integration/ui/{history_accessibility_browser,sidebar_logout_browser}.mjs`. Targeted pytest on Python 3.11.3 passed 87 and 88 subtests, with one integration case deselected locally for the incompatible crypto dependency. Web Node suite passed 161, and typecheck, lint, build and `git diff --check` passed. Chrome on local Next and synthetic endpoints passed desktop and mobile account/modal checks and History timer/quote checks. Corrected stale expectations for scope wording and a duplicate browser-test variable; typecheck passed after Next finished writing its generated types.
- **Review.** A second local build with timer `false` and citations `0` passed the corresponding Chrome absence assertions. Hosted CI, official rollout, live #143 smoke, and supervisor acceptance are recorded separately. No production question or raw provider output was collected for this review.
- **CI recheck.** [Run 47479171943](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47479171943) passed Python, database, image checks and Firefox. Chromium and WebKit matched a legitimate response duration while searching the entire page for a retry-delay phrase. The assertion now checks only the busy alert.

### SPEC-V02-9 v13 Markdown and response deadlines

- **Subtask and baseline.** `SPEC-V02-9-V13-RICH-ANSWER`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started from clean `58d14d7063e2b3f1323255da0015da01db05874d` on `RAG_finance_app:phase3/completion`. Inputs were the pinned NB23 engine, existing staging live-result wire format, cache v12 and synthetic browser fixtures.
- **Implemented.** Direct Markdown with citation references and verified chart values, a v13 response-cache namespace, bounded generation and refusal handling, and timely terminal-state display. Runtime and overlay paths: `src/phase3/rag_runtime/answer_presentation.py`, `src/phase3/rag_runtime/arvan_live_dispatch.py`, `src/phase3/rag_runtime/arvan_turn_policy.py`, `src/phase3/rag_runtime/provider_generation.py`, `infra/nb23-v4/arvan_gateway.py`, `apps/api/product_session_api.py`. UI paths: `apps/web/src/ui/answer-markdown.tsx`, `apps/web/src/ui/product-chat.tsx`, `apps/web/app/history/history.css`. Tests: `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/api/test_arvan_turn_policy.py`, `tests/phase3/integration/ui/history_accessibility_browser.mjs`.
- **Decision.** v12 assembled unlabeled output as conceptual bullets when the provider omitted layout. Preserve model Markdown and validate quote references through the pinned quote gate. A failed citation holds the rich answer because partial claim salvage cannot authorize the other parts of its Markdown. The 150-second watcher stays armed during persistence, a recorded timeout can be read before the durable status write, and the browser has its own 150-second limit from send. Generation uses 55 seconds for the initial call and up to 20 for one shared retry. Valid abstention and an explicit provider refusal need no repair.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck` and `TMPDIR=/tmp npm test` passed (162 Node tests). Started Next locally with `node apps/web/node_modules/next/dist/bin/next dev apps/web -H 127.0.0.1 -p 32195` and ran `HISTORY_BROWSER_BASE=http://127.0.0.1:32195 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs`. Chrome passed the desktop/mobile layout, heading/table/list/blockquote/chart, invalid chart, quote disclosure and scrolling-banner checks. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 84 tests and 78 subtests. `git diff --check` passed.
- **Failures and re-check.** The first suite run exposed an immediate cache-reuse race when cache write was moved after completion. Cache write again precedes the completion callback and the rerun passed. The 429 integration case was deselected because the installed cryptography binary is incompatible with local Python 3.11.
- **Open issues and acceptance.** No deployment, live model call, matched trace for the reported 275.1-second check question or supervisor acceptance. Source establishes paths that could delay visible terminal status and shows the previous 95-second generation ceiling, but neither observation identifies the cause of a given live turn. Exact quote and chart-value checks are local structural evidence only. No change to either Module 00/01 Gate.

### SPEC-V02-9 v14 response parser incident

- **Subtask and baseline.** `SPEC-V02-9-V14-PARSER`, Module 10 activities 2 and 4 (`P3M10-A02/A04`), Module 14 activity 3 (`P3M14-A03`). Started at clean `c7778d5298a311e5ff744d8cfcaf02707a3b8cb9` on `RAG_finance_app:phase3/completion`. Live baseline prompt-v4/cache v13 and the unchanged pinned NB23 engine.
- **Evidence and decision.** Read only bounded codes and durations through `journalctl -u rag-arvan-api --since <ActiveEnterTimestamp> --no-pager -o short-iso` and SQLite URI `mode=ro` on `attempt-telemetry.sqlite3`. Four held attempts from 06:45:58 through 06:50:09 UTC on 2026-12-06 showed four initial `OUTPUT_NOT_VALID_JSON` repairs, then three `OUTPUT_NOT_VALID_JSON` holds and one `OUTPUT_SCHEMA_INVALID` hold. All eight provider completions reported `stop`. Retrieval took 43.576–46.067 seconds and generation 8.779–10.136 seconds. The provider body was not collected, so the exact offending character and subtype of the final schema hold are unknown. This was not a provider timeout or Python runtime exception in those four attempts.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` accepts raw JSON string controls and strips only a bounded optional legacy nested-JSON chart on parse failure. `src/phase3/rag_runtime/answer_presentation.py` uses non-JSON chart rows at generation, validates chart values against checked quotations, retains cited prose and tables when optional material is invalid, and preserves a verbatim-excerpt fallback. The pinned quote check remains mandatory. `src/phase3/rag_runtime/arvan_live_dispatch.py` switches to v14. `tests/phase3/api/test_arvan_live_dispatch.py` covers the parse/gate failure classes. The prompt registry row is added in a follow-up documentation commit to record the real tagged SHA without self-reference.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck`, and `TMPDIR=/tmp npm test` passed (162 Node tests). Next loopback `node apps/web/node_modules/next/dist/bin/next dev apps/web -H 127.0.0.1 -p 32196` plus `HISTORY_BROWSER_BASE=http://127.0.0.1:32196 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs` passed. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 85 tests and 78 subtests. `git diff --check` passed.
- **Failures and re-check.** The first local Python run caught a literal-quote syntax error in the chart recovery regex during collection. Changed the Python string delimiter and confirmed the selected suite passed. The 429 integration case was deselected due to the installed cryptography binary's Python 3.11 incompatibility.
- **Open issues and acceptance.** Authorized rollout and post-rollout service/log checks follow the push. No fresh model call is part of this checkpoint. Exact quote checks and fixture regressions are not independent semantic verification, live producer acceptance, or Module 00/01 Gate evidence. Supervisor acceptance is pending.

### SPEC-V02-9 v15 delimited answers and Markdown lead-ins

- **Subtask and baseline.** `SPEC-V02-9-V15-DELIMITED-ANSWER`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started from clean `25b8946d8306aa2e97142a01f6086824bf2c5613` on `RAG_finance_app:phase3/completion`. Inputs were prompt-v5, cache v14, the unchanged pinned NB23 engine, and the staging/browser fixtures.
- **Live evidence and decision.** Read allowlisted codes and counters via `journalctl -u rag-arvan-api --since <ActiveEnterTimestamp> --no-pager -o short-iso` and SQLite URI `mode=ro` on `attempt-telemetry.sqlite3` and `answers.sqlite3`. On 2026-12-06 UTC, the two held v14 attempts in the reported window ended at 07:00:48 and 07:02:42 with `OUTPUT_NOT_VALID_JSON` after repair. Completions reported `stop` with 347–687 tokens, under the existing 4096 cap. The successful attempt ending at 07:03:38 had a saved colon lead-in followed by a blockquote, with no list or chart between them. The original model payload is unavailable, so the record does not show whether generation omitted the list or projection filtered it.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` parses raw Markdown and citation JSON in separate delimited blocks, retaining the legacy JSON path. `src/phase3/rag_runtime/answer_presentation.py` requests a direct opening and removes the trailing colon when its following list/table/chart is absent after projection. `src/phase3/rag_runtime/arvan_live_dispatch.py` switches repair to the delimited contract and moves the cache namespace to v15. `tests/phase3/api/test_arvan_live_dispatch.py` covers multiline comparison, verbatim quote evidence, legacy fallback, malformed framing, and dangling colon regressions. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck`, and `TMPDIR=/tmp npm test` passed (162 Node tests). Next loopback `node apps/web/node_modules/next/dist/bin/next dev apps/web -H 127.0.0.1 -p 32197` plus `HISTORY_BROWSER_BASE=http://127.0.0.1:32197 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs` passed. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 86 tests and 80 subtests. `git diff --check` passed. The 429 integration case was deselected due to the local cryptography ABI incompatibility.
- **Open issues and acceptance.** No new gateway request or live semantic acceptance is included. Authorized rollout and post-rollout service/log checks follow the push. These checks do not advance Module 00/01 or establish supervisor acceptance.

### SPEC-V02-9 v16 comparison citation recovery

- **Subtask and baseline.** `SPEC-V02-9-V16-CITED-COMPARISON`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `89332c0b6675e9eefc6d4e17e3f3a059d4e6a088` on `RAG_finance_app:phase3/completion`. Inputs were prompt-v6, cache v15, unchanged pinned NB23 bytes and isolated regression fixtures.
- **Live evidence and decision.** Read allowlisted reason codes via `journalctl -u rag-arvan-api --since <ActiveEnterTimestamp> --no-pager -o short-iso` and SQLite URI `mode=ro` against `attempt-telemetry.sqlite3`. The v15 cold attempt started at 2026-12-06 07:18:31 UTC, retried `OUTPUT_NOT_VALID_JSON`, and ended `QUOTE_NOT_IN_REFERENCED_CHUNK` at 07:19:42. Both provider completions reported `stop`. The JSON code was shared by delimiter and citation-parse failures, so it does not identify which syntax defect occurred first. No raw response was retained.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` tolerates marker spacing/case, Markdown/code fences, omitted closing markers with a recoverable boundary, and legacy JSON. `src/phase3/rag_runtime/result_contract_gate.py` can rebind a quote only to one other retrieved chunk with a verified span. The overlay retains valid citations when the only issues are individual citation failures; the original citation ordinal is used by `src/phase3/rag_runtime/answer_presentation.py` to omit unsupported blocks. `src/phase3/rag_runtime/arvan_live_dispatch.py` wires the recovery and cache v16. `tests/phase3/api/test_arvan_live_dispatch.py` covers the mixed failures, wrong and ambiguous sources, format variants and non-recoverable global errors. `docs/PROMPT_VERSIONS.md` records the resulting tagged SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 86 tests and 80 subtests. `git diff --check` passed. The 429 case was deselected for the existing local cryptography ABI incompatibility.
- **Open issues and acceptance.** The authorized rollout and single live comparison submission follow this commit. No live result or supervisor acceptance is recorded in this source checkpoint, and no Module 00/01 status is advanced.

### SPEC-V02-9 v17 intact cited steps and fallback cache fence

- **Subtask and baseline.** `SPEC-V02-9-V17-CITED-BLOCKS`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Began at clean `8c358e2fc55f9f24d14992035ab799b76e6dcc40` on `RAG_finance_app:phase3/completion`. Inputs were prompt-v7, cache v16, pinned NB23 bytes and isolated regression fixtures.
- **Evidence and decision.** Read bounded codes via `journalctl -u rag-arvan-api --since <ActiveEnterTimestamp> --no-pager -o short-iso` and SQLite URI `mode=ro` against `attempt-telemetry.sqlite3`. The previous authorized v16 comparison miss at 07:26:59 UTC ended at 07:27:48 with one stopped completion and no repair. Its recorded response was verbatim-quote fallback and was written to cache. Later logs at 10:08:32 and 10:09:48 showed a cache hit and a fresh ANSWER, respectively, with no JSON or quote failure in those events. Individual Markdown lines could be removed even when an adjacent step had a valid citation.
- **Implemented.** `src/phase3/rag_runtime/answer_presentation.py` recognizes common citation marker forms, uses cited list/table scope for nearby unmarked material when its numbers are attested, preserves and renumbers retained steps, and fixes citation-adjacent punctuation. `src/phase3/rag_runtime/result_contract_gate.py` folds Persian punctuation only where it does not change numeric separators and returns the original substring. `infra/nb23-v4/arvan_gateway.py` makes uncited prose eligible for the existing bounded repair before offering source excerpts. `src/phase3/rag_runtime/arvan_live_dispatch.py` wires the fallback marker and v17. `src/phase3/rag_runtime/arvan_turn_policy.py` excludes direct-quote fallback from cache. `tests/phase3/api/test_arvan_live_dispatch.py` covers the regressions. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 88 tests and 80 subtests. `git diff --check` passed. The 429 case was deselected for the existing local cryptography ABI incompatibility.
- **Open issues and acceptance.** The authorized rollout and two live submissions follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v18 text sources and comparison tables

- **Subtask and baseline.** `SPEC-V02-9-V18-TEXT-SOURCES`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `38b2878564bd6becf2afeeea894a1ff3e9d22320` on `RAG_finance_app:phase3/completion`. Inputs were prompt-v8/cache v17, unchanged pinned NB23 bytes, and isolated fixtures.
- **Evidence and decision.** Read allowlisted reason codes via `journalctl -u rag-arvan-api --since <ActiveEnterTimestamp> --no-pager -o short-iso` and SQLite URI `mode=ro` against `attempt-telemetry.sqlite3`. On 2026-12-06 UTC, v17 comparison completed at 10:19:37 after one `OUTPUT_NOT_VALID_JSON` retry, but its saved API Markdown lacked a table. v17 budget ended at 10:20:42 with `OUTPUT_NOT_VALID_JSON` on both calls. The code used the same reason for delimiter fallback and citation JSON syntax errors and did not ask for provider response_format. No raw generation survived, so the exact parser sub-branch and whether a raw table ever existed are unknown. Source showed that the backend kept a table only if at least one row passed its narrow scope, leaving an orphan heading if all failed.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` accepts line-based SOURCES with original ordinals and retains legacy JSON decoding. `src/phase3/rag_runtime/answer_presentation.py` binds source IDs to retrieved chunks, preserves valid table scope, and removes empty sections. `src/phase3/rag_runtime/result_contract_gate.py` supports unique verified spans for missing source IDs. `src/phase3/rag_runtime/arvan_live_dispatch.py` uses non-JSON repair instructions and v18. `apps/web/src/ui/answer-markdown.tsx` decodes delimiter and row variants without consuming a following note. `tests/phase3/api/test_arvan_live_dispatch.py` and `tests/phase3/integration/ui/history_accessibility_browser.mjs` contain the regressions. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck` and `TMPDIR=/tmp npm test` passed (162 Node tests). Started Next with `node apps/web/node_modules/next/dist/bin/next dev apps/web -H 127.0.0.1 -p 32198` and ran `HISTORY_BROWSER_BASE=http://127.0.0.1:32198 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs`. Chrome passed the mixed-edge table test. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 88 tests and 80 subtests. `git diff --check` passed. The 429 case was deselected for the existing local cryptography ABI incompatibility.
- **Open issues and acceptance.** The authorized rollout and two live submissions follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v19 sourced income chart and presentation polish

- **Subtask and baseline.** `SPEC-V02-9-V19-CHART-POLISH`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `02ed7f5dc3be2bb0c4df6b3b57d35c0a617bb271` on `RAG_finance_app:phase3/completion`, with prompt-v9/cache v18, the pinned NB23 engine, and isolated fixtures.
- **Live evidence and decision.** Matched the exact question's v18 cache digest and write time with allowlisted `journalctl -u rag-arvan-api` fields and SQLite `mode=ro` reads of `answers.sqlite3` and `attempt-telemetry.sqlite3`. On 2026-12-06 UTC the matched request ran from 10:49:37 to 10:50:21. Queue 1 ms, retrieval 39,285 ms, generation 4,602 ms, cache save 17 ms. One provider completion ended with `stop`; no repair or timeout occurred. Saved Markdown had six citations and no chart. The reported 235.8-second display duration cannot be attributed from those server records. Kept the existing server time budget based on this evidence.
- **Implemented.** `src/phase3/rag_runtime/answer_presentation.py` requires comparative charts when supported by the sources, handles numbered or bulleted closing questions and isolated double periods, and asks for second-person phrasing. Chart values still require attestation from validated quotes. `src/phase3/rag_runtime/arvan_live_dispatch.py` uses cache v19. `apps/web/app/history/history.css` protects first-column labels on narrow screens. Regressions are in `tests/phase3/api/test_arvan_live_dispatch.py` and `tests/phase3/integration/ui/history_accessibility_browser.mjs`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck` and `TMPDIR=/tmp npm test` passed (162 Node tests). Started Next with `node apps/web/node_modules/next/dist/bin/next dev apps/web -H 127.0.0.1 -p 32199` and ran `TMPDIR=/tmp HISTORY_BROWSER_BASE=http://127.0.0.1:32199 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs`. Chrome passed the four-bar chart and table checks on desktop and mobile. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 89 tests and 80 subtests. `git diff --check` passed.
- **Failures and re-check.** The first suite run caught an old single-bar fixture string that no longer matched its two-bar chart. Replaced the fixture's JSON line in the plain-format test and reran successfully. The 429 case was deselected for the existing local cryptography ABI incompatibility.
- **Open issues and acceptance.** The authorized rollout and single fresh income question follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v20 optional chart isolation

- **Subtask and baseline.** `SPEC-V02-9-V20-OPTIONAL-CHART`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `2d1199c765189137d6f390e74f8a157b2cac7b10` on `RAG_finance_app:phase3/completion` with prompt-v10/cache v19, the pinned NB23 engine, and isolated fixtures.
- **Evidence and decision.** Matched the two supplied exact questions to attempts using a read-only PostgreSQL join of user message, send receipt and execution attempt, with output limited to test labels, timestamps, state and allowlisted journal metadata. Used `journalctl -u rag-arvan-api --since 2026-12-06T11:13:29+00:00 --no-pager -o json` and SQLite URI `mode=ro` against `attempt-telemetry.sqlite3`. Q-016 (11:45:53–11:47:17 UTC) had `OUTPUT_SCHEMA_INVALID` then an ANSWER without a cache write, consistent with the reported excerpt fallback. Retrieval took 47,104 ms and generation 35,621 ms. Q-238 (11:47:37 UTC) held both attempts with `INVALID_OUTCOME_OR_MISSING_CLAIM_CITATIONS`; two more submissions at 11:48:44 and 11:49:58 held with `ROLE_OR_FINISH_REVIEW` plus `OUTPUT_NOT_VALID_JSON` on length, then `OUTPUT_NOT_VALID_JSON` on stop. One nearby successful request starting at 11:42:18 UTC retried `OUTPUT_SCHEMA_INVALID` and wrote a cache entry, but Q-046 cannot be identified exactly from its external label alone. Provider payloads were unavailable, so these codes do not identify a specific malformed character, table or chart. The raw quote fallback bypassed the ordinary presentation punctuation cleanup.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` separates optional charts after a completed citations block and keeps normal citations and role checks even if the optional tail hits the output limit. `src/phase3/rag_runtime/answer_presentation.py` isolates chart validation, requires three distinct labeled categories, protects prose and table boundaries, and normalizes repeated punctuation in prose and fallback presentation while retaining verbatim citations. `src/phase3/rag_runtime/arvan_live_dispatch.py` requests no chart on repair and uses cache v20. Regression tests are in `tests/phase3/api/test_arvan_live_dispatch.py`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 92 tests and 80 subtests. The 429 case was deselected for the existing local cryptography ABI incompatibility. `cd apps/web && TMPDIR=/tmp npm test` passed 162 tests. `git diff --check` passed.
- **Open issues and acceptance.** The authorized rollout and two live comparison submissions follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v21 native text answer validation

- **Subtask and baseline.** `SPEC-V02-9-V21-TEXT-VALIDATION`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `b7d174501d94f3c7fc75c81f4ef84de11bfd0ff8` on `RAG_finance_app:phase3/completion`, with prompt-v11/cache v20, pinned NB23 bytes, and isolated fixtures.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-06T11:59:35+00:00 --no-pager -o json` events, matched supplied questions through a read-only PostgreSQL join of messages, receipts and attempts, and cross-checked Q-238 with the prior authorized test witness. Q-238 retried `OUTPUT_SCHEMA_INVALID` and held `OUTPUT_NOT_VALID_JSON`. Q-008 at 12:05:16 UTC retried `OUTPUT_NOT_VALID_JSON` and held `INVALID_OUTCOME_OR_MISSING_CLAIM_CITATIONS`. Q-005 at 12:06:23 UTC was written to cache after one stop. Q-089 at 12:08:21 UTC retried `INVALID_OUTCOME_OR_MISSING_CLAIM_CITATIONS`; its uncached retry returned the reported source-excerpt fallback. Raw provider bodies were not retained. The v20 overlay routed native framing misses into JSON parsing and passed successful parses through the notebook claims schema. The same overlay retried if presentation dropped all grounded lines, then substituted source excerpts after repair.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` now parses only text for answer generation and replaces the notebook claims-validation block for both attempts. `src/phase3/rag_runtime/answer_presentation.py` verifies source spans directly, recovers exact spans from the body when the source block is missing, retains the sourced prose around note boxes and removes the transcript fallback. `src/phase3/rag_runtime/arvan_live_dispatch.py` uses that overlay for both attempts, updates repair guidance and uses cache v21. `src/phase3/rag_runtime/attempt_telemetry.py` records bounded native validation reasons. Regressions are in `tests/phase3/api/test_arvan_live_dispatch.py`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 93 tests and 80 subtests. The 429 case was deselected for the existing local cryptography ABI incompatibility. `git diff --check` passed.
- **Failures and re-check.** The first suite caught citation ordinals being treated as financial numbers and a missing public projection import during overlay replacement. Preserve the existing public cap, strip ordinals before number checks, and use direct text validation issues in the queue regression. The rerun passed.
- **Open issues and acceptance.** The authorized rollout and three live questions follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v22 source-boundary and intact answer blocks

- **Subtask and baseline.** `SPEC-V02-9-V22-SOURCE-BOUNDARY`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `caf3ad5e7d6dcacddd81f902914e2e15f9b7a334` on `RAG_finance_app:phase3/completion` with prompt-v12/cache v21, pinned NB23 bytes, and isolated fixtures.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-06T12:18:25+00:00 --no-pager -o json` events, matched by a read-only PostgreSQL join of messages, receipts and attempts with output restricted to labels and aggregate metadata. Q-016 started at 12:28:33 UTC, stopped once and wrote to cache. Q-211 started at 12:31:45 UTC, retried `ANSWER_TEXT_MISSING` at 12:32:39 and wrote the repair at 12:32:43. No raw generation was retained. The v21 parser matched only two or three closing angle brackets and selected the last source boundary. Its projection checked table rows and paragraphs individually and could count only a note as grounded body. Kept whole grounded tables and paragraphs, retained the hard check on unsupported numeric values, and rejected empty answer shells before publication and cache writes.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` accepts malformed angle counts and separates the first real source boundary and implicit source lines. `src/phase3/rag_runtime/answer_presentation.py` sanitizes tags and stray source rows without removing real tables, retains complete cited blocks, and checks for a main body. `src/phase3/rag_runtime/arvan_live_dispatch.py` and `src/phase3/rag_runtime/arvan_turn_policy.py` enforce the final output and cache guards with cache v22. Regression tests are in `tests/phase3/api/test_arvan_live_dispatch.py`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 97 tests and 82 subtests. The 429 case was deselected for the existing local cryptography ABI incompatibility. `git diff --check` passed.
- **Failures and re-check.** The first suite caught an invalid-chart boundary leaking a label after tag removal and an unsupported numeric step suppressing the rest of a list. Fixed chart boundary precedence and kept the individual numeric hold while preserving the ordered qualitative block. The rerun passed.
- **Open issues and acceptance.** The authorized rollout and three live checks follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v23 comparison cell validation

- **Subtask and baseline.** `SPEC-V02-9-V23-COMPARISON-CELLS`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `e317e13ced06dcca3123d75cfc1e4fd20311adea` on `RAG_finance_app:phase3/completion`. Inputs were prompt-v13/cache v22, pinned NB23 bytes, and isolated fixtures. `git status --porcelain=v1 -b` showed no working changes and `prompt-v13` was already tagged.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-06T12:41:08+00:00 --no-pager -o json` events and matched the prior authorized Q-016 test witness. Q-016 started at 12:43:56 UTC. Both completions ended `stop` with 2,223 and 2,133 completion tokens. The first triggered `ANSWER_TEXT_MISSING` at 12:44:54 and the repair ended with the same reason at 12:45:01. There was no cache write. Raw outputs were deleted by the normal scratch-directory lifecycle, and v22 shared the same reason for missing initial text and missing projected body. The reproducible code defect was wholesale comparison-table rejection when one cell contained an unattested number. Preserve every independently supported qualitative cell and remove the entire unsupported cell to avoid changing its claim by deleting only its number.
- **Implemented.** `src/phase3/rag_runtime/answer_presentation.py` retains qualitative comparison rows, requests a sourced purchase-versus-rent table and note, and distinguishes missing projected body. `src/phase3/rag_runtime/arvan_live_dispatch.py` updates repair guidance and cache v23. `infra/nb23-v4/arvan_gateway.py` and `src/phase3/rag_runtime/attempt_telemetry.py` handle the new validation reason. `tests/phase3/api/test_arvan_live_dispatch.py` covers an unsupported comparison cell surrounded by valid material, a preserved note and a malformed source boundary. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 98 tests and 82 subtests. The 429 case was deselected for the existing local cryptography ABI incompatibility. `cd apps/web && TMPDIR=/tmp npm test` passed 162 tests. `git diff --check` passed.
- **Open issues and acceptance.** The authorized rollout and single live Q-016 submission follow this checkpoint. The prior successful Q-238 and Q-211 were not resubmitted. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v24 evidence budget and rich finance Markdown

- **Subtask and baseline.** `SPEC-V02-9-V24-EVIDENCE-AND-MARKDOWN`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `209394ed57e4e9bc2263e2a22847c51ef5b4ea10` on `RAG_finance_app:phase3/completion`, with prompt-v14/cache v23, pinned NB23 bytes, and isolated UI and Python fixtures.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-06T12:53:42+00:00 --no-pager -o json` events, matched exact or distinctive supplied question text inside a read-only PostgreSQL join, and cross-checked SQLite URI `mode=ro` against `attempt-telemetry.sqlite3`. Q-011 at 13:10:38 UTC took 46,222 ms retrieval and 23,088 ms generation. First completion reported `stop` and `ANSWER_TEXT_MISSING` triggered repair at 13:11:27. Repair ended with `LIVE_TIMEOUT` and `TimeoutError`. Q-262 at 13:11:56 UTC took 42,692 ms retrieval and 5,196 ms generation, returned and cached an ANSWER after one stopped completion. The reported 82-second duration and raw candidate bullets cannot be attributed from server logs. Reproduced v23's unordered paragraph grouping dropping neighboring grounded bullets when one contained an unattested amount.
- **Implemented.** `src/phase3/rag_runtime/provider_generation.py` and `src/phase3/rag_runtime/arvan_live_dispatch.py` apply an early absolute evidence-review deadline for repair of missing text or witnesses and return honest abstention for unresolved evidence rather than starting an over-budget repair. Other provider failures retain their distinct outcome. `src/phase3/rag_runtime/answer_presentation.py` preserves separately grounded bullets, removes isolated initial Latin words and generic titles, unwraps singleton steps, retains sourced formulas and requests distributions as charts. `infra/nb23-v4/arvan_gateway.py` keeps malformed optional chart tails out of the reasoning metadata gate. `apps/web/src/ui/answer-markdown.tsx` and `apps/web/app/history/history.css` render typed callouts, formula cards, ordered steppers and RTL flow. Regression tests are in `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/ui/answer-markdown.test.mjs`, and `tests/phase3/integration/ui/history_accessibility_browser.mjs`. Dispatch uses cache v24. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck`, and `TMPDIR=/tmp npm test` passed (163 Node tests). Next on 127.0.0.1:32204 and `TMPDIR=/tmp HISTORY_BROWSER_BASE=http://127.0.0.1:32204 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs` passed all four render types on desktop and mobile. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/rag-6c-python-cache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 102 tests and 82 subtests. `git diff --check` passed.
- **Failures and re-check.** Full `python3 -m pytest -q -p no:cacheprovider tests/phase3 --tb=short` with the same PYTHONPATH stopped at collection with 19 local dependency errors on both the new tree and a pristine archive of the baseline. Local Python 3.11 cannot load the installed MySQL Shell cryptography extension. Trying its matching Python 3.13 could import cryptography and libpq, but lacked matching pydantic-core/rpds and Python Playwright imports. One targeted HTTP 429 case was also deselected due to the cryptography incompatibility. Full Python was not green.
- **Open issues and acceptance.** The authorized rollout and only four specified live questions follow. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v25 answer boundary, repair completeness and RTL formula

- **Subtask and baseline.** `SPEC-V02-9-V25-REPAIR-AND-RTL`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started from `2e55b72cebc31956aad045fd165b138adc360631` on `RAG_finance_app:phase3/completion` with prompt-v15/cache v24 and pinned NB23 bytes. The local uncommitted delimiter edits from the first installment were carried forward.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-07T03:39:25+00:00 --no-pager -o json` events. Matched the prior authorized Q-262 witness at 03:42:34 UTC. First completion stopped with 1,063 tokens and retried `ANSWER_TEXT_MISSING`. Repair stopped with 1,259 tokens and was cached at 03:43:13. Read-only inspection of the saved synthetic result counted two lines and no bullets or warning. The unretained model body cannot show if it omitted the list or projection dropped it. Repair guidance explicitly prioritized a single quotation, so it now requests separate verified witnesses for all grounded signs.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` stops the visible body at duplicate or incomplete wire boundaries. `src/phase3/rag_runtime/answer_presentation.py` strips internal status labels, rejects a lone narrative sentence with a follow-up before public output/cache, and gives the proper subtraction order in the system prompt. `src/phase3/rag_runtime/arvan_live_dispatch.py` broadens cited repair guidance and uses cache v25. `apps/web/src/ui/answer-markdown.tsx` and `apps/web/app/history/history.css` explicitly set RTL and bidi isolation for formulas. Regression tests are in `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/ui/answer-markdown.test.mjs`, and `tests/phase3/integration/ui/history_accessibility_browser.mjs`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** In `apps/web`, `npm run lint`, `npm run typecheck`, and `TMPDIR=/tmp npm test` passed (163 Node tests). Next on 127.0.0.1:32205 and `TMPDIR=/tmp HISTORY_BROWSER_BASE=http://127.0.0.1:32205 PLAYWRIGHT_MODULE=/tmp/rag-ui-playwright-R5HJDk/package/index.mjs CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' node tests/phase3/integration/ui/history_accessibility_browser.mjs` passed formula RTL checks. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/rag-v25-pycache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 104 tests and 84 subtests. `git diff --check` passed.
- **Failures and re-check.** The previous temp Python source cache had been removed. Reconstructed local test imports from its existing Python 3.11 bytecode files and verified targeted tests. One HTTP 429 case still requires compatible cryptography. Full `python3 -m pytest -q -p no:cacheprovider tests/phase3 --tb=short` with that same PYTHONPATH stopped at collection with the same 29 local dependency errors on this tree and a pristine baseline archive.
- **Open issues and acceptance.** The rollout and four authorized real questions follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v26 verified net-worth formula witnesses

- **Subtask and baseline.** `SPEC-V02-9-V26-FORMULA-WITNESS`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `a7bd9987e2b98da1b96306245c20f1d369f563ca` on `RAG_finance_app:phase3/completion`, with prompt-v16/cache v25 and the unchanged pinned NB23 engine.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-07T04:19:49+00:00 --no-pager -o json` events and matched the previous authorized Q-008 witness at 04:24:09 UTC. The first 426-token completion stopped and retried `VERIFIED_SOURCE_MISSING` at 04:24:45. The 902-token repair stopped at 04:24:50 and recorded `ARVAN_EVIDENCE_ABSTAIN` / `INSUFFICIENT_VERIFIED_ANSWER`, with no cache write. Raw model text was not retained. The v25 diff showed a reproducible loss of implicit source rows between END_ANSWER and END_SOURCES when no SOURCES opening was emitted. Exact citation matching also treated mathematical minus and the ASCII minus as different characters. Neither defect can be assigned uniquely to the historical attempt.
- **Implemented.** `infra/nb23-v4/arvan_gateway.py` retains those implicit witness rows while continuing to cut duplicate answer text. `src/phase3/rag_runtime/result_contract_gate.py` equates the minus glyphs while returning the verbatim source span. `src/phase3/rag_runtime/answer_presentation.py` requests a separate net-worth equation with grounded numbered steps, and recognizes a verified explicit equivalent definition in retrieved text if native and body quote matching fail. It rejects reversed arithmetic and absent evidence. `src/phase3/rag_runtime/arvan_live_dispatch.py` uses cache v26. Regressions are in `tests/phase3/api/test_arvan_live_dispatch.py`. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/rag-v25-pycache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 106 tests and 84 subtests. The 429 fixture still requires a compatible local cryptography extension. `cd apps/web && TMPDIR=/tmp npm test` passed 163 tests. `git diff --check` passed.
- **Open issues and acceptance.** The authorized rollout and single exact Q-008 submission follow this checkpoint. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v27 bounded late evidence repair

- **Subtask and baseline.** `SPEC-V02-9-V27-LATE-EVIDENCE-REPAIR`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at clean `0bce1d59f56d9657a7912a6b143aa966dd3e918b` on `RAG_finance_app:phase3/completion` with prompt-v17/cache v26 and the unchanged pinned NB23 engine.
- **Evidence and decision.** Read allowlisted `journalctl -u rag-arvan-api --since 2026-12-07T04:31:06+00:00 --no-pager -o json` events matched to the exact authorized Q-316 question using a read-only PostgreSQL join. Attempts started 04:43:35 and 04:46:08 UTC, stopped after about 45 and 46 seconds with 1,469 and 332 completion tokens, and immediately recorded `ARVAN_EVIDENCE_ABSTAIN / INSUFFICIENT_VERIFIED_ANSWER`. Neither had a repair event. The v26 diff did not modify the retry budget. The existing policy refuses an evidence repair when less than 15 seconds remain in its 56-second window. That reproduces the observed path with the v25 Q-316 recoverable `ANSWER_TEXT_MISSING` fixture. The old abstention event did not record underlying issue codes, and the raw payloads are unavailable, so parser subtypes cannot be assigned to either historic attempt.
- **Implemented.** `src/phase3/rag_runtime/provider_generation.py` allows one repair for stopped text/witness errors with at least eight seconds remaining, still within the same absolute cutoff. Empty provider content retains its existing allowance. Abstention now records allowlisted issue codes. `src/phase3/rag_runtime/arvan_live_dispatch.py` uses cache v27. `tests/phase3/api/test_arvan_live_dispatch.py` reproduces both late repair categories and verifies the 10-second cap in a synthetic attempt at second 46. The existing later evidence miss still abstains without repair. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/rag-v25-pycache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 107 tests and 86 subtests. The 429 fixture still requires a compatible local cryptography extension. `cd apps/web && TMPDIR=/tmp npm test` passed 163 tests. `git diff --check` passed.
- **Open issues and acceptance.** The authorized rollout and two exact single-turn real questions follow. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v28 author-supplied professional prompt

- **Subtask and baseline.** `SPEC-V02-9-V28-AUTHOR-PROMPT`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at `c4b02c0c58a9baebd82abaea479a84bdb19b0b27` on `RAG_finance_app:phase3/completion`, prompt-v18/cache v27 with unchanged pinned NB23 bytes. An existing untracked prompt reference was outside the change.
- **Implemented and decision.** Applied the two user-provided prompt constants verbatim in `src/phase3/rag_runtime/answer_presentation.py` and `src/phase3/rag_runtime/arvan_live_dispatch.py`. The latter selects cache v28. Updated the obsolete prompt string assertions in `tests/phase3/api/test_arvan_live_dispatch.py` and `tests/phase3/api/test_arvan_turn_policy.py`. Parser, scope routing logic, retry timing and UI were unchanged. `docs/PROMPT_VERSIONS.md` records the true tagged code SHA in a follow-up documentation commit.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/rag-v25-pycache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 107 tests and 86 subtests. The 429 fixture still requires a compatible local cryptography extension. `cd apps/web && TMPDIR=/tmp npm test` passed 163 tests. `git diff --check` passed.
- **Failures and re-check.** The first targeted run found obsolete persona, phrasing and citation assertions in the scope integration test, which were updated to match the supplied prompt and passed on rerun.
- **Open issues and acceptance.** The authorized deployment and three narrowly scoped live questions follow. No live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### SPEC-V02-9 v29 closing paragraph

- **Subtask and baseline.** `SPEC-V02-9-V29-CLOSING`, Module 10 activities 2 and 4 (`P3M10-A02/A04`) and Module 14 activity 3 (`P3M14-A03`). Started at `f4ca50a` on `RAG_finance_app:phase3/completion`, prompt-v19/cache v28. The pre-existing untracked prompt reference is outside this change.
- **Implemented and decision.** Replaced the closing line in `src/phase3/rag_runtime/answer_presentation.py` with the supplied wording. `src/phase3/rag_runtime/arvan_live_dispatch.py` advances the cache to v29. The prompt registry records the tagged code commit in a follow-up documentation commit. No parser, repair, router or UI changes.
- **Tested locally.** `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/tmp/rag-v25-pycache:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry' --tb=short` passed 107 tests and 86 subtests. The 429 fixture requires a compatible local cryptography extension. `cd apps/web && TMPDIR=/tmp npm test` passed 163 tests. `git diff --check` passed.
- **Open issues and acceptance.** The authorized rollout follows. Generation tests are conditional on successful non-generative gateway authentication because the v28 witness returned HTTP 401. No new live result or supervisor acceptance is recorded here, and no Module 00/01 status is advanced.

### Chat UX stabilization, milestone 1

- **Subtask and baseline.** `CHAT-UX-M1`, `P3M10-A02` and `P3M14-A03`. Started at `8e844656` on clean branch `fix/chat-ux-and-runtime`; prompt-v20 and cache v29 are frozen.
- **Implemented.** `apps/web/src/ui/product-chat.tsx` retains the active chat in the URL after owner validation, restores in-session scroll per chat, exposes authorized folder creation and expands the selected chat’s destination, adds message copy controls, and limits retries to the most recent turn. `apps/web/app/history/history.css` styles copy controls. `tests/phase3/integration/ui/history_accessibility_browser.mjs` checks reload selection, copy availability and latest-only retry.
- **Tested.** `npm run lint`, `npm run typecheck`, `TMPDIR=/tmp npm test` (163), `npm run build` and `git diff --check` passed. Chrome fixture passed against the production build on loopback. Fixed the initial Turbopack dependency-symlink failure by cloning existing local dependencies into the worktree and updated the retry fixture to address the newest turn.
- **Open issues and acceptance.** Local fixture evidence only. No deployment, Module 00/01 advancement or supervisor acceptance.

### Chat UX and runtime, milestone 2 — P3M10-A02 (Module 10)

- Baseline is milestone 1 (`209d505`) on `fix/chat-ux-and-runtime`, with `prompt-v20` and `grounded-cache-v29` frozen.
- Implemented local fragment handling and conversation-scoped dispatch in `src/phase3/rag_runtime/arvan_live_dispatch.py`, cancel and response projection in `apps/api/product_session_api.py`, and per-conversation sends plus distinct Persian notices in `apps/web/src/{history/client.ts,ui/product-chat.tsx}` and `apps/web/app/history/history.css`. Tests cover admission and cancellation in `tests/phase3/api/test_arvan_{turn_policy,live_dispatch}.py` and the error mapping in `tests/phase3/ui/history-client.test.mjs`.
- Stop releases admission immediately after durable cancellation. Late results do not publish. Existing error fields remain readable alongside the new chat codes.
- Tested the Python turn-policy, live-dispatch and cache-migration suites (108 passed, 2 skipped, 86 subtests). The API quota integration test could not import local `psycopg` and was deselected on rerun. Ran `npm run lint`, `npm run typecheck`, `TMPDIR=/tmp npm test` (164 passed), `npm run build` and `git diff --check`. The build emitted existing auth tracing warnings.
- Implementation and local verification recorded. Production verification and supervisor acceptance are pending.

### Chat UX and runtime, milestone 3 — P3M10-A02 (Module 10)

- Baseline is milestone 2 (`a55b58f`) on `fix/chat-ux-and-runtime`. Prompt and cache remain at `prompt-v20` and `grounded-cache-v29`.
- Reproduced a formula-only output locally. `verified_answer_markdown` could remove an entire prose paragraph for one unsupported figure while retaining the separately validated formula card. It now recovers independently cited sentences and still excludes the unsupported example. Changed `src/phase3/rag_runtime/answer_presentation.py` and `tests/phase3/api/test_arvan_live_dispatch.py`.
- Re-ran the Python turn-policy, live-dispatch and cache-migration suites (109 passed, 2 skipped, 86 subtests). One API quota test remained deselected because local `psycopg` was unavailable. `git diff --check` and the frozen constant comparison against baseline passed.
- Production payload for the historical Q-008 was unavailable to this check. Local reproduction and verification are complete. Production verification and supervisor acceptance are pending.

### CHAT-FOLDER-HISTORY — P3M10-A02 (Module 10) and P3M14-A03 (Module 14)

- Baseline is `7d08bfe3891e6c89bf0955edd20b64d04235713f` on `phase3/completion`. Prompt-v20, cache v29 and the existing signed Product v1 documents are the inputs.
- Implemented atomic folder creation via the signed, CSRF-checked BFF and the owner-scoped repository transaction. Added sidebar metadata to signed message detail so refresh and move can select and reveal the real folder and title. Increased only the private messages-page byte bound. Moved copy controls below message cards and clear send/action errors on selection changes.
- Runtime paths are `apps/api/{history_api,product_session_api}.py`, `src/phase3/storage/postgres/repository.py`, `apps/web/src/{auth/server/product-session,history/client,history/proxy}.ts`, `apps/web/src/ui/product-chat.tsx` and `apps/web/app/history/history.css`. Tests changed in the API folder route, UI history client/proxy and Chrome history suites.
- Read-only PostgreSQL/SQLite inspection and the production history handler replay found 31 saved messages in Chat 14. The first page was HTTP 200 from the API and 151,569 UTF-8 bytes before the correction, above the old 65,536-byte BFF cap. Folder creation previously returned from the BFF without forwarding a signed create operation.
- Both net-worth turns were saved and had READY/ANSWER rows. The earlier saved Markdown contains a formula fence. The later one has no equation, and the original provider text is unavailable. No persistence or presentation change was made on that evidence.
- Local checks include `npm run lint`, `npm run typecheck`, `TMPDIR=/tmp npm test` (167 passed), `npm run build`, and `git diff --check`. The focused turn-policy/dispatch/cache pytest selection passed 111 tests and 86 subtests. The local quota integration test was deselected because the Mac runner has no psycopg. The five folder/soft-delete API route tests passed using `python3.13 -m unittest discover -v -s tests/phase3/api -p test_conversation_soft_delete.py` against isolated source with the existing server Python dependencies.
- Chrome passed with a loopback production build using `tests/phase3/integration/ui/history_accessibility_browser.mjs`, including folder refresh, move, create, error clearing, and copy control geometry.
- Production verification follows this commit. Supervisor acceptance remains separate.

### CHAT-MENU-STREAM — P3M10-A02 (Module 10) and P3M14-A03 (Module 14)

- Baseline is `ae10c4129a6b909b6c5dff6734e10a388e04e2f5` on `phase3/completion`. Prompt-v20, cache v29, the History contract and owner checks remain pinned.
- The folder menu now creates a chat from either collapsed or expanded state. Sidebar layouts retain the folder trigger at 320px. Copy controls stay outside the bubble, use a slate SVG and show a check on copy. Cool focus and selection styles replace warm outlines. Bubble text wraps long tokens without changing normal Persian word boundaries.
- Successful signed history list and detail pages now use bounded stream buffering with backpressure instead of rejecting a completed page at a fixed total byte size. Cursor pagination, upstream timeouts, small response bounds for other operations, and authenticated scope are preserved.
- Runtime paths are `apps/web/app/history/history.css`, `apps/web/src/{ui/product-chat.tsx,auth/server/product-session.ts,history/proxy.ts}`. Updated the Node oversized history test, Chrome folder/mobile fixture and the backend no-store test to exercise a method that still returns 405 after signed folder creation was added.
- `npm run lint`, `npm run typecheck`, `TMPDIR=/tmp npm test` (167 passed), `npm run build` and `git diff --check` passed. Chrome passed the regression for collapsed-folder creation, refresh, move, a 320px sidebar and single-line «سلام». The Node test consumed three pages of 40 synthetic turns, each larger than 4 MiB.
- Local full API discovery hit incompatible cached Python dependencies. The focused pytest selection passed 111 tests and 86 subtests, with one quota test deselected due to missing local dependencies. Backend `python3.13 -m unittest discover -v -s tests/phase3/api` passed in an isolated source export after including tracked fixtures (313 run, 2 skipped). The pytest-only turn-policy module was covered by the local targeted run.
- Production verification follows this commit. Supervisor acceptance remains separate.

### CHAT-OUTCOME-INTENT — P3M10-A02 (Module 10) and P3M14-A03 (Module 14)

- Baseline is `b4e4b627e2badfcd00dac38dd2fcb48f8b76e066` on `phase3/completion`. Prompt constants, grounded-cache-v29 and the bytes of its gateway fingerprint input match the baseline.
- Existing folder menu behavior passed the guard. API, BFF and client now carry the six user-facing outcomes with distinct messages and treatment. Known offline sends stop before POST, uncertain interrupted sends retain correlation for recovery, and a successful send or history refresh clears transient errors.
- Live seven-day journal samples most often recorded `OUTPUT_NOT_VALID_JSON` (11) and `QUOTE_NOT_IN_REFERENCED_CHUNK` (7). The runtime can recover an accidental typed JSON envelope or a response whose source block completed at the token boundary, through the same verified-source gate. The projection preserves an explanation after a heading following a quote. Genuine review outcomes record structured reason and stage.
- Recognized greetings, chitchat, incomplete requests, assistant-identity queries and clearly out-of-scope requests use distinct local guidance. The standalone definition of financial literacy still reaches RAG.
- Runtime paths changed in `apps/api/product_session_api.py`, Web history CSS, signed product session transport, history proxy/client and ProductChat, and `src/phase3/rag_runtime/{answer_presentation,arvan_live_dispatch,provider_generation}.py`. Tests changed in the Python live dispatch and turn-policy suites, Node history client, and Chrome history fixture.
- Focused Python ran 114 passed and 86 subtests, with one quota test deselected for local dependency availability. Full local Phase 3 pytest discovery was attempted and blocked during collection by Python dependencies. Isolated API unittest discovery completed with 315 run and two skips. Production and supervisor verification remain separate.
- Final Web verification passed ESLint, TypeScript, 169 Node tests, the production build and the Chrome history fixture. The browser fixture checks that a known offline send creates no POST and that unusable, unavailable and source-abstention results expose distinct UI codes. `git diff --check` passed.

### ROUDI-V21-REVIEW — P3M10-A02/A04 (Module 10) and P3M14-A03 (Module 14)

- **Baseline.** `RAG_finance_app:phase3/completion`, starting HEAD `63441f120e222571c76e47fe63086e8458a08c04`, `prompt-v20` and `grounded-cache-v29`. The branch and checkout were observed with Git. The review tally and requested refinements were provided by the user. Product fixtures and the pinned NB23 input were used at their starting versions.
- **Implemented.** `src/phase3/rag_runtime/answer_presentation.py` adds per-item explanations, grounded step-by-step examples and analogies, precise ordered definitions, and the new «تلنگر» marker. `src/phase3/rag_runtime/arvan_live_dispatch.py` isolates the response cache with `grounded-cache-v30`. `apps/web/src/ui/answer-markdown.tsx` and `apps/web/app/history/history.css` distinguish «تلنگر» and saved «هشدار». Unit and browser coverage is in `tests/phase3/api/test_arvan_live_dispatch.py`, `tests/phase3/ui/answer-markdown.test.mjs`, and `tests/phase3/integration/ui/history_accessibility_browser.mjs`. Review evidence is in [the closure ledger](../../docs/PHASE3_CLOSURE_AND_BUG_LEDGER.md#item-5--پلکان-توانمندی-مالی).
- **Decision.** Preserve retrieved stage names and definitions. The reviewed label mapping differs from the live index. The original source storage and the worker's active copy matched by SHA-256. A read-only immutable SQLite scan of all 3,488 `points` decoded string opcodes with `pickletools.genops`; the closure ledger records the authoritative excerpts, chunk IDs, and digest. An initial direct SQLite open through the container process root failed; the immutable source database provided the byte-identical read.
- **Tested.** `TMPDIR=/tmp PYTHONPATH=/tmp/roudi-v21-python:. python3 -m pytest -q -p no:cacheprovider tests/phase3/api/test_arvan_live_dispatch.py tests/phase3/api/test_arvan_turn_policy.py tests/phase3/api/test_response_cache_migration.py -k 'not test_live_api_exhaustion_response_is_429_without_retry'` passed 116 tests and 98 subtests. The deselected case failed on missing PyJWT when run. Full `pytest -q -p no:cacheprovider --continue-on-collection-errors tests` reported 528 passed, 10 skipped, 120 failed and 53 errors, including CI-only integration prerequisites, missing dependencies and local sandbox restrictions. In `apps/web`, `TMPDIR=/tmp npm test` passed 169 tests after setting the fixture temp directory, and `npm run lint`, `npm run typecheck`, `TMPDIR=/tmp npm run build` (two existing tracing warnings), and `git diff --check` passed. Chrome passed `tests/phase3/integration/ui/history_accessibility_browser.mjs` against the loopback production build using `HISTORY_BROWSER_BASE=http://127.0.0.1:32221`, cached Playwright Core 1.65.1 and Google Chrome, including the new and legacy callouts.
- **Open and accepted.** Supervisor acceptance for v21 is pending. A source decision is required to revise the indexed terminology; the prompt follows retrieved evidence. Deployment and live smoke are separate from fixture verification. Module 00/01 gate status is outside this checkpoint.
- **Registration.** [The prompt version ledger](../../docs/PROMPT_VERSIONS.md) registers the tagged application SHA, date, cache namespace, runtime paths, behavior and prompt-only rollback. The registration commit follows the tagged implementation so it can record the full implementation SHA.
- **Baseline comparison.** Exported the starting HEAD to a temporary directory with `git archive` and repeated the same full pytest command with the same cached dependencies. Starting HEAD reported 520 passed, 12 skipped, 124 failed and 53 errors. Comparing the `FAILED` and `ERROR` node IDs found no candidate-only entries. Four registry-provenance checks also failed in the baseline export, where Git history is absent.
