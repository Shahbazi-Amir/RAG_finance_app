# SPEC-V02-8 router, tone, retry and settings

The baseline was `acf13500b55bca98e0126fc1da30a89710645b18` on `phase3/completion`, pinned by `v0.2.9-arvan-100users-stable`. The deployed implementation was `aa33a9baeed510b5268b24d71e40b7775e9c7a68`. [Implementation CI #47063375855](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47063375855) passed 7/7. Trivy reported 0 Critical and 0 High for both images.

## Implementation and local checks

- Standalone prompts enter the existing local policy and response-cache lookup first. The dispatcher can then classify a cache miss with a bounded Gemini scope request. Financial cues, contextual turns and uncertain classifications take the grounded RAG path. The frozen gateway and the deployed cache namespace retain their original bytes and version.
- The warmer style guidance applies to citation advisory generation. The result contract still requires valid citations and preserves `NO_ANSWER`.
- Retry creates a new signed receipt for the original owner-scoped user message. The History projection follows the latest attempt, and the composer preserves its draft.
- The verified OIDC username supplies the account footer and profile. The settings dialog exposes account sessions, actual usage, pilot plan, archive, profile, text size and support. Logout uses the protected POST path.
- Local Web typecheck, lint, build and 159 Node tests passed. Local History, dispatcher and targeted turn-policy checks passed. Hosted CI covered PostgreSQL, signed session handling and Chromium, Firefox and WebKit.

## Deployment

Arvan used `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`. Five services were active. The public probes returned 100/100 HTTP 200 across login and capabilities. Schema checks confirmed 012–016. The direct logout GET returned 405. The credential source and systemd mount checks confirmed 0600 and 0440. The INT8 model and configured Gemini-2.5-Flash-lite were verified. A live worker probe measured 100 fresh reranker pairs. The named pilot account was left outside the deployment and test scope.

The preflight observed a row created after the 63-key baseline. The supervisor authorized preserving all 64 rows. Read-only SQLite key-set comparison confirmed all 64 pre-deploy keys remained, including the 63 historical keys. The deployment did not delete the additional row.

## Live browser

A disposable account signed in through the public OIDC flow. Chrome verified the account name and its actual initial, all six account actions, and all seven settings sections. The settings witness exercised the nested sessions manager, the live usage progress bar, the profile name and the text-size control.

The exact query «رییس جمهور ایران کیه؟» returned the scope response in 3.94 s, 4.04 s and 3.85 s. The instrumented runs recorded 2,323 ms and 2,478 ms in the router with empty retrieval and generation stages, confirming that the request bypassed the reranker. The browser missed the requested end-to-end target of under 3 seconds. Keep the latency criterion open for this deployment.

The browser observed a single Retry POST while preserving a pre-existing draft. The cited replacement took the place of the timeout card. Both UI and PostgreSQL showed one original question, and PostgreSQL showed two receipts. Reload restored one question and the cited replacement.

A fresh contextual follow-up rendered a second cited answer in 46.39 s through the deployed advisory path. The earlier Retry used an existing cached answer. The witness verifies the new advisory path and citation rendering. Tone is qualitative.

The logout menu sent a protected POST, returned HTTP 303 and reached the Keycloak login form (HTTP 200). Direct GET returned 405. Temporary account deletion returned 204 and subsequent lookup 404. Verification showed zero scoped Product records, SQLite answer, quota and telemetry rows, and remaining aliases. The SQLite response cache retained the exact pre-test set of 64 keys, including all 63 historical keys.

The first browser harness attempt timed out at Keycloak setup. Early runs also exposed two harness issues: clicking the account button before hydration or with a synthetic click, and counting only the unparameterized Send URL. The final run used real mouse events after History was ready and counted Retry's signed query URL. The final run verified the functional scenarios independently of the latency threshold. Supervisor acceptance remains separate.

## Polish follow-up

The follow-up started from `1014ef18b45e59585602106758ea254136e52362`. Code commit `5f17c4d66fde789af702a403e7b4af9d1285d2a9` passed [CI #47076099747](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47076099747) 7/7. Both image scans had 0 Critical and 0 High. Local Web typecheck, lint, build and 159 Node tests passed with `TMPDIR=/tmp` for the Node fixture. Seventeen targeted Python tests passed.

The footer uses the account label, verified username and initial. Plan, profile and personalization have separate dialogs. Settings contains sessions, usage and archive. Support has its own route with help, contact status and a downloadable problem report. A support phone number and ticket intake destination have yet to be supplied.

The waiting label now says «در حال بررسی پرسش...». The exact presidential question matches the local scope rule before any retrieval scheduling or remote classifier call. Targeted coverage exercises it both with and without supplied turns, while the separate remote-router test still covers the fall-back path.

The first Polish deployment preflight observed 66 SQLite rows and stopped before copying release files. A read-only count identified 64 rows dated before the previous rollout, including the 63 historical rows, and two later rows. The supervisor then authorized deploying with all 66 rows preserved. The rollout used `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`. Exact before and after comparisons confirmed all 66 pre-deploy keys remained, including the 63 historical keys. All five services were active. The source and runtime credential modes were 0600 and 0440. Direct GET logout returned 405. The designated account was outside the deployment and verification scope.

Public probes returned 100/100 HTTP 200 across login and capabilities. The database verified migrations 012–016. The live worker exposed INT8 and returned 100 fresh reranker pairs. The answer model remained Gemini-2.5-Flash-lite.

A new temporary account on `https://ragfinance.ir` verified the «حساب کاربری» footer with the actual username and first letter, with no plan badge. Chrome exercised Plan with both current and upgrade headings, independent Profile and Personalization, the exact three Settings tabs, and the standalone Support page with its help, contact and reporting sections and the link back to chat.

The exact presidential question rendered its scope response in 1.18 s in a fresh conversation and 1.36 s with previous messages. Timings started at Send and ended at rendering. The browser observed «در حال بررسی پرسش...» while waiting. The account-scoped attempt rows recorded empty remote routing, retrieval and generation stages for both messages. This meets the under-three-second criterion that the original rollout missed.

Direct logout GET returned 405, the browser POST returned 303 and the Keycloak login form returned 200. Disposable account deletion returned 204 and subsequent lookup 404. Verification showed zero scoped Product records, SQLite answer, quota and telemetry rows, and remaining aliases. The final key-set comparison retained all 66 pre-test keys, including 63/63 historical keys.
