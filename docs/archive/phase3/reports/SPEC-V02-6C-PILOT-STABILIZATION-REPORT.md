# SPEC-V02-6C — Pilot stabilization

## CP-0 and CP-1

`phase3/completion` started at `d5f8a9ba2e57b36158975d3fe303ea50857ee398`. The local peeled stable tag `v0.2.6-arvan-100users-stable` and the origin peeled ref both pointed to that commit. The origin annotated object is `f8b100c524c5d287fabf8ea5f2b45ff380d63600`.

- **BUG-37.** The 5C witness was a contextual example request using two memory turns. The provider completed and a single quote repair ran. Evidence validation after repair still rejected the result, so the public projection showed a technical failure. A timeout is unsupported by this witness. The rejected provider text was unavailable. The App overlay now asks the retry to select a verbatim retrieved sentence and its original chunk number before forming a supported claim. For an example, it asks for an attested example or a grounded practical step with an explicit coverage gap. The provider bounds, citation evidence gate, and gateway-derived cache namespace are preserved. The synthetic replay tests both a valid correction and a second mismatch.
- **BUG-42.** Two API journal events at `2026-12-02T05:46:08Z` show list 503s after 91 and 119 ms. The PostgreSQL clone log contained two concurrent-update serialization errors in the session admission path at that same second, zero deadlocks and zero connection rejections in the surrounding six-second sample. This establishes the observed failure mechanism by timestamp and operation. The logs have no common PostgreSQL/API request ID. Product signed History creates a DB connection per attempt. List reads use a writable repeatable-read transaction for replay and coherent cursor pagination. A rolled-back admission conflict now retries list once with a fresh transaction, a fresh proof verification and the original request bytes. A repeated failure remains a 503. The journal adds bounded diagnosis fields.
- **BUG-05.** The historical generic generation exception cannot distinguish upstream failure modes. The current provider path allows 180 seconds per attempt within the shared 240-second retry budget, logs allowlisted HTTP statuses and classifies socket/transport timeouts. Its contract repair has a separate 45-second per-call cap within that budget. There was no evidence for a new timeout change.
- **BUG-21.** The detector matches the whole normalized input for social messages. Job-and-income prompts with substantive text do not meet that rule, including the greeting-prefixed regression. The exact historical symptom remains unverified. The 5B live witness took the financial route.
- **BUG-38.** The original debt prompt was already cached. The independent live miss, write, hit and cleanup witness is pending.

## Verification

- `python3 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` passed 27 tests. `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py` passed 17.
- `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159 tests), and `git diff --check` passed.
- The local signed API and turn-policy suites were blocked by missing Python dependencies. The hosted suites and operational gates remain pending. Supervisor acceptance remains separate.

## CP-2 deployment and health

Code `e1df554bbfa9044e8f1879f85be561ddddaddbd4` passed [CI #46978489501](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46978489501), 7/7. The API suite ran 277 tests, turn policy 38, and the hosted signed Product session test suite 6 with real isolated PostgreSQL and Keycloak. Trivy recorded 0 Critical and 0 High for both images. An offline attempt to complete the remaining local Python tests located cached psycopg/pytest and a bundled PyJWT. The available cryptography build needed a newer Python ABI and the newer interpreter lacked a compatible local Pydantic core. The signed API and full turn-policy suites were verified on CI.

The deployment staged the two changed runtime files from that commit after comparing them to the host baseline, then ran `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` on `rag-finance-arvan`. Both staged file hashes matched the commit. The deploy and follow-up checks returned these results.

| Check | Result |
| --- | --- |
| Units | rag-arvan-worker, rag-arvan-api, rag-arvan-bootstrap-oidc, rag-arvan-web and nginx active (5/5) |
| Public health | Login (followed redirect) 50/50 and product capabilities 50/50 HTTP 200 |
| #143 | Protected ingress smoke passed, logout GET returned 405, private mTLS passed |
| PostgreSQL | 012/013 column and function witnesses, validated 014 text constraint and 015 timestamp column present |
| Protected files | Protected source file bytes and 0600 modes matched preflight. Runtime systemd credential mount 0440 |
| Worker and model | Active INT8 model file, offline retrieval returned `fresh_reranker_pairs=100`, generation constant `Gemini-2.5-Flash-lite` |
| SQLite | 63 keys before, 63 after, intersection 63/63 |

## CP-3 live matrix and cleanup

The browser witness ran on `https://ragfinance.ir` under a unique temporary account. It used the browser for sign-in and sidebar checks, and same-origin History requests from the authenticated browser for the final model and cache proofs. The final `python3 -B /tmp/rag-6c-browser.py` run exited zero.

| Witness | Observed result |
| --- | --- |
| BUG-42 sequential | 12 complete cursor traversals, 24/24 HTTP 200, 20 + 3 rows with 23 unique IDs in each traversal |
| BUG-42 overlapping | Eight same-session request pairs, 16/16 HTTP 200 and zero 503 |
| 6B sidebar | Disclosure collapsed and reopened. Row context menu opened the delete confirmation and Cancel closed it |
| BUG-38 cold | A previously absent personal-budget question gave `READY/ANSWER`, one quoted claim, 42.49 s. Its trace recorded `cache_miss` then `cache_write`. All 63 baseline rows remained, with one additional row at the exact computed test key |
| BUG-38 warm | The identical question sent into a new conversation gave `READY/ANSWER`, one quoted claim, 0.16 s. Its trace recorded `cache_hit` |
| BUG-37 first follow-up | Same warm conversation, `READY/ANSWER`, two quoted claims, 41.25 s |
| BUG-37 contextual example | Same conversation after that follow-up, `READY/ANSWER`, three quoted claims, 45.55 s |

The live harness sent one POST per question and polled the corresponding message in History every two seconds until completion. Each accepted result had a nonempty quote and chunk ID for every claim. The retry-and-revalidate branch is covered by the synthetic regression. The live example establishes the cited user journey at the History API.

The cache witness derived the key from the configured worker fingerprint, gateway bytes, model and question normalization. It verified absence across the current and compatible key candidates before dispatch, and verified all 63 baseline keys had at least 20 minutes remaining. The tagged test key was removed after the witness. The complete post-cleanup key set equaled the pre-run set (63/63). Keycloak deletion returned 204 and subsequent lookup 404. Scoped Product rows, SQLite answers, quota and attempt rows and browser aliases were removed. The witness used only its temporary account.

The first run timed out on a stale row selector and removed its temporary account. The second confirmed pagination, sidebar and a real cache write. History already returned a quoted result while the browser still displayed a pending state. Reselecting the thread displayed the result, but the next Send remained disabled. That run removed its temporary account and test key and restored the exact 63-key baseline. The final run verified the model/cache path via the same-origin History API. The browser Send readiness observation remains open and separate from the API pass. The underlying polling cause was not established.

## CP-4 registry and handoff

The registry records BUG-37, BUG-38 and BUG-42 with the scope of the witnesses above. BUG-05 and BUG-21 remain open for historical attribution. BUG-43 is the future sidebar Pin, Rename, Archive and Delete menu. Supervisor acceptance remains separate.

## Hotfix 1 — Browser Send reconciliation

The supervisor accepted the 6C backend, infrastructure and backlog scope at `d28ed35291502e1e72307fbbeacd0e321fc8a67f` and requested a live browser check before release tagging.

**Cause.** The product component rendered verified History results from its thread state. The global Send guard independently read its local attempt state. A History read could therefore render a READY answer while an acknowledged attempt still had no terminal live result. The live-mode status error path left the attempt pending and continued to rely on the same status lookup. The BFF and the detail API expose separate signed reads for these views. The original Chrome witness did not capture the status HTTP response, so the exact transport failure is unknown.

**Correction.** An owner-validated History READY result now settles the exact conversation and acknowledged message, exits the local waiting state and removes the persisted recovery checkpoint. Polling consults paginated History if the status path stays pending or fails temporarily. Subsequent History pages can resolve the pending message without expanding the visible pagination. A later stale poll cannot regress the READY state. Local cancellation and owner invalidation still take precedence. One user action remains one POST.

**Verification.** `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159/159), and `git diff --check` passed. The browser fixture reproduces HTTP 503 on status after an accepted Send, then exposes READY only through History. It checks a cited answer, NO_ANSWER, clearance of the checkpoint, Send readiness and no duplicate POST. The existing Stop and sidebar coverage ran with it in Chromium, Firefox and WebKit.

**Code and deployment.** `ba1e252a9d0b26c41f3e2d0334b8498eb6317375` passed [CI #46988391848](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46988391848), 7/7 with Trivy 0 Critical and 0 High in both API and Web. On `rag-finance-arvan`, only the changed UI source was staged from the checked commit. `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` returned zero. Five services were active, protected-file hashes and 0600/0440 modes matched, private smoke and #143 passed, logout GET returned 405, and the cache key intersection was 63/63. The deployment did not access the designated test account.

**Live browser.** `python3 -B /tmp/rag-6c-hotfix-browser.py` exited zero against `https://ragfinance.ir`. The harness verified a usable warm query against read-only SQLite before submitting. Chrome clicked the real Send control for a base question, a contextual follow-up, and a contextual example. Cited replies rendered after 1.45 s, 45.27 s and 152.8 s. The waiting UI and Stop closed for each response. The final unsent draft enabled Send with exactly three POSTs and no page reload or thread reselection between responses.

**Cleanup and acceptance.** The witness only used a newly provisioned disposable account. Keycloak deletion returned 204 and lookup returned 404. Verification showed zero scoped Product rows, SQLite answers, quota and attempt rows and browser aliases. The full response-cache key set exactly matched its 63-key pre-run set under read-only verification. `test1` was excluded from the fixture. The browser acceptance evidence is ready for the supervisor. No tag was created.
