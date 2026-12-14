# Bugs and fixes

This register tracks changes and regression evidence for the Arvan pilot.

| ID | Problem | Root cause or current evidence | Related files | Status | Fix commit or tag | Regression prevention |
| --- | --- | --- | --- | --- | --- | --- |
| BUG-01 | Concurrent submissions returned `503 ENGINE_BUSY` or expired after about 30 seconds in the queue. | The 30-second queue deadline was shorter than a single retrieval at the observed peak. Four admission slots share one CPU retrieval worker. | [Dispatch](../src/phase3/rag_runtime/arvan_live_dispatch.py), [Nginx](../infra/arvan-staging/templates/ragfinance.ir.conf), [Web API client](../apps/web/src/auth/server/product-session.ts) | FIXED | `ce10f65` | The queue allows 180 seconds (target 150–180), with 180–240-second transport budgets. Test four independent owners, one active request per owner and bounded expiry. |
| BUG-02 | Multipart questions could return incomplete coverage. | Rewrite and generation instructions did not explicitly preserve each part and disclose gaps in evidence. | [Gateway prompts](../infra/nb23-v4/arvan_gateway.py) | FIXED | `ce10f65` | Test that prompts preserve all parts, require precise quotes and explicitly flag unsupported sections. Verify both parts of live multipart answers. |
| BUG-03 | Positive `reasoning_tokens` could hold a clean grounded answer. | Provider usage counters were treated as exposed answer text. | [Gateway](../infra/nb23-v4/arvan_gateway.py), [result contract](../src/phase3/rag_runtime/result_contract_gate.py) | FIXED | `1a73ca4d` | Assert that positive usage emits a private warning only for a validated clean answer. Assert rejection for reasoning present in the displayed answer. |
| BUG-04 (#149) | `REASONING_CONTENT_PRESENT` could hold a clean answer when the provider delivered reasoning separately. | The candidate drops `reasoning_content`, `reasoning` and `reasoning_details` before validating provider answer content. The result gate rejects reasoning markers in answer text and quotes, and the API applies the marker policy again when serving saved answers. The prompt asks for plain, respectful Persian while preserving exact quotes and grounding. | [Gateway](../infra/nb23-v4/arvan_gateway.py), [result contract](../src/phase3/rag_runtime/result_contract_gate.py), [regression tests](../tests/phase3/api/test_arvan_live_dispatch.py) | FIXED in App; live acceptance pending | `941edc6` | Python 3.11.3: `python3.11 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` (28 passed) and `python3.11 -B -m unittest discover -s tests/phase3/api -p test_staging_result_gate.py` (10 passed). The regression covers a clean answer with separate reasoning, inline markers, and markers in citations and saved projections. Pytest was unavailable in the checked environments. |
| BUG-05 (#150) | A follow-up without prior answers could appear as an evidence gap, and rejected generation output appeared as a generic technical failure. | The local candidate reserves `NO_ANSWER` for validated provider abstention, returns `CLARIFICATION` for context-free follow-ups, and exposes `REVIEW_REQUIRED / NO_USABLE_RESPONSE` in polling and History after bounded repair fails. Timeout and provider unavailability remain distinct. The exact upstream cause of the historical ~100-second error is still unknown. | [Gateway](../infra/nb23-v4/arvan_gateway.py), [dispatch](../src/phase3/rag_runtime/arvan_live_dispatch.py), [API](../apps/api/product_session_api.py), [web decoder tests](../tests/phase3/ui/history-client.test.mjs) | FIXED in App; live acceptance pending | `a402602` | Python 3.11.3: `python3.11 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` (30 passed) and the same command with `test_staging_result_gate.py` (10 passed). `TMPDIR=/tmp npm --prefix apps/web test` (160 passed) covers live polling and History decoding, including HTTP 503. |
| BUG-06 | Users reported automatic logout after about 2–5 minutes. | Without `session_absolute_seconds`, bootstrap defaults to idle 120 seconds and absolute 500 seconds. The live profile and issued cookie used an absolute lifetime of 28,800 seconds. The session remained valid after 310 seconds without activity. | [OIDC bootstrap](../src/phase3/auth/bootstrap_oidc.py), [private staging bootstrap](../apps/api/private_staging_bootstrap_asgi.py) | FIXED | `f1d1c7801da9103ad2cf5f3749e72cec4acaff80` | Verify the effective absolute lifetime and authenticate a session after more than five minutes of inactivity. |
| BUG-07 | A stale session cookie could return users to the sign-out page after expiry. | The browser alias could outlive the Product session. The login route now checks Product session status, clears stale cookies on expiry and preserves CSRF validation on sign-out. A live POST replay with a stale alias redirected to a usable login form without a loop. | [Login](../apps/web/app/login/route.ts), [logout](../apps/web/app/api/auth/logout/route.ts) | FIXED | `f1d1c7801da9103ad2cf5f3749e72cec4acaff80` | Cover expired-cookie redirects and fail-closed handling of API outages. |
| BUG-08 | The strict live 4/4 gate previously failed on producer evidence or format. | In the 3E run at `f1d1c7801da9103ad2cf5f3749e72cec4acaff80`, question 4 (single-part) returned `REVIEW_REQUIRED` and `CONTRACT_GATE_HELD` after 109.210 seconds. The send returned 202 and the poll returned 200. Telemetry recorded queue 35,914 ms, retrieval 37,369 ms, generation 31,628 ms and contract gate 0 ms, with no save timing. The stored category cannot identify the historical producer rule or establish a cache hit. Code review found two independent paths: invalid cached projections ended the attempt instead of triggering fresh retrieval, and role/finish or usage/output-cap checks could collapse into the generic producer code. The candidate rejects unusable cache entries, performs fresh retrieval, and records the two producer categories separately with one bounded, fully validated retry. | [Gateway](../infra/nb23-v4/arvan_gateway.py), [dispatch](../src/phase3/rag_runtime/arvan_live_dispatch.py), [telemetry](../src/phase3/rag_runtime/attempt_telemetry.py) | FIXED | `49d211bfa0837c98d0a8ce0c202f9bf14513a235` ([CI Run 46360838378](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46360838378), 7/7) | Capture a safe producer issue code and reproduce that rule in a regression test. Keep citation and quote validation in force. |
| BUG-09 | After sign-in, chat could show “Secure sign-out” alongside an expired-session message. | The page rendered from a parseable cookie, while the History proxy independently checked the alias and Product session. The UI also mapped invalid History documents to an unauthorized presentation. A fresh temporary-account HTTP probe returned 200 for both landing and history, so it did not identify a particular historical 401 or prove a proxy/header failure. | [Chat entry](../apps/web/app/history/page.tsx), [login](../apps/web/app/login/route.ts), [logout](../apps/web/app/api/auth/logout/route.ts), [chat UI](../apps/web/src/ui/product-chat.tsx) | FIXED | `82b97d3daacc73bf4854e3ca8949386fa6e346ee` ([CI 46243505208](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46243505208), 7/7 and Trivy 0 CRITICAL / 0 HIGH) | Live Chromium on 2026-11-29 verified sign-in, landing and History HTTP 200, one-click sign-out with cookie clearance, stale-alias redirect to login, and fresh sign-in with History HTTP 200. All five services stayed active, with 100/100 health and #143 PASS. |
| BUG-10 | A History HTTP 200 could still hide chats and disable Send. | The persisted History projection includes terminal `REVIEW_REQUIRED` and `UNKNOWN` results. The Web client accepted only `READY` and rejected the entire conversation page, which fed the owner-revalidation failure UI. | [History decoder](../apps/web/src/history/client.ts), [chat UI](../apps/web/src/ui/product-chat.tsx) | FIXED | `c4a51e77cdbd5e32a93c3c7d804c9ea39ee6a1a4` ([CI 46251142282](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46251142282), 7/7, Trivy 0 CRITICAL / 0 HIGH) | Browser regression replayed list and detail HTTP 200 with persisted failure states and verified the composer. Live Chromium re-opened real saved history on a temporary pilot account, saw list and detail HTTP 200 and verified Send was enabled. All five services were active, with 100/100 health and #143 PASS. |

3D passed CI and the operational smoke gate. Live acceptance returned three grounded answers of four. BUG-04 and BUG-05 remain open until the strict 4/4 gate passes.

3E candidate `f1d1c78` passed the live authentication smoke. The session cookie had an eight-hour lifetime, the idle session still authenticated after 310 seconds and a CSRF-validated sign-out replay with the stale alias returned to the login form. The four-user answer gate returned 2/4 grounded answers, with `OUTPUT_NOT_VALID_JSON` and `PRODUCER_EVIDENCE_OR_FORMAT` on the other two attempts. Release closure and the BUG-04 and BUG-05 status transitions remain pending.


3H deployed `2bbfce146010e4280b29c42647d9ec3b588b012b` after [CI 46303934513](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46303934513) passed 7/7 and both images recorded 0 Critical and 0 High. Arvan health was 100/100 with #143 PASS and all five services active. The parallel gate yielded 4/4 cited answers in 67.711–155.295 seconds. The exact question “سواد مالی چیه؟” first returned `QUOTE_NOT_IN_REFERENCED_CHUNK` after 91.519 seconds. The next cold request returned five cited claims in 79.224 seconds and a fresh owner's warm request returned five cited claims with a confirmed cache hit in 0.482 seconds. BUG-08 remains OPEN because the first cold request failed the quote check. The stable tag was withheld.

### BUG-08 live verification on SPEC-V02-3P

Arvan served `49d211bfa0837c98d0a8ce0c202f9bf14513a235` with `Gemini-2.5-Flash-lite`. All 5 services were active, public health returned 100/100 HTTP 200, and the #143 checks passed, including mTLS.

Four separate temporary accounts submitted concurrently through the public History API. Each submission returned HTTP 202 and its terminal poll returned HTTP 200 with a fresh, cited Persian answer. The API journal supplied token counts and finish reasons, and attempt telemetry supplied generation time, including any retry.

| Request | Model | Status | Generation (ms) | Completion tokens | Reasoning tokens | Finish reason | 504 | Retry |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| 1 | Gemini-2.5-Flash-lite | ANSWER | 2439 | 194 | 0 | stop | 0 | 0 |
| 2 | Gemini-2.5-Flash-lite | ANSWER | 6270 | 207 | 0 | stop | 0 | 1 |
| 3 | Gemini-2.5-Flash-lite | ANSWER | 2856 | 232 | 0 | stop | 0 | 0 |
| 4 | Gemini-2.5-Flash-lite | ANSWER | 3200 | 318 | 0 | stop | 0 | 0 |

The four-user gate passed 4/4 with zero `LIVE_TIMEOUT`, final HTTP 503 or 504, `PROVIDER_COMPLETION_CAP_EXCEEDED`, `QUOTE_NOT_IN_REFERENCED_CHUNK`, or empty HTTP responses. The initial generation for request 2 produced a provider metrics event with 147 completion tokens and no provider HTTP error. Its internal retry reason was not recorded. All 4 temporary accounts were deleted and a Keycloak lookup verified that the run left zero accounts.

## SPEC-V02-4 to SPEC-V02-5B

Here FIXED records a delivered correction with the stated evidence. Owner acceptance remains pending.

| ID | Issue or requirement | Status | Exact change or evidence | Verification |
| --- | --- | --- | --- | --- |
| BUG-11 | Evaluate CPU reranker latency and reduced retrieval depth without losing evidence | DEFERRED | `665f02bc85dc9fa6ea7d3ae9b6f2075433c5f5c7` | Depths 50 and 35 lost evidence. The active settings stayed at 100 and INT8. |
| BUG-12 | Producer retry telemetry did not identify safely classified contract or transport causes | FIXED | `ac66de425b4d4c7055e71a22e5db4a2a3593784f` | Allowlisted retry reasons and counters. No question or provider payload in the event. |
| BUG-13 | FP32 candidate changed ranking and lost one reference citation | DEFERRED | Audit recorded in `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105` for executable baseline `ac66de425b4d4c7055e71a22e5db4a2a3593784f` | 12/13 citations retained versus 13/13 INT8. Keep the existing INT8. |
| BUG-14 | Product session eviction, short TTL and nonselective loss on unauthorized responses | FIXED | `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105`, recovery evidence `6d5d5c5124a23e69da86f0aa674f83fc9b8409a2` | Three concurrent sessions with independent aliases, fourth evicts oldest, 30/90-day policy and distinct temporary authentication errors. |
| BUG-15 | Product logout needed browser completion at the IdP while preserving other sessions | FIXED | `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105` | Live POST returned 303 to discovery endpoint. Registered callback worked and surviving sessions returned 200. GET returned 405. |
| BUG-16 | Old SQLite schema and invalid cache results | FIXED | `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105` | Additive version column, invalid-result eviction, safe cache events and 55/55 original cache rows preserved at deployment. |
| BUG-17 | Review and technical failure could be confused with insufficient evidence | FIXED | `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105` | Separate DTO paths and Persian messages for ANSWER, NO_ANSWER, REVIEW_REQUIRED and technical failures. |
| BUG-18 | Old cached financial-literacy results were unreachable across version and question-mark changes | FIXED | `3f4f6a22a6497c3d4ba9261a3b32add82978327d` | Approved historical namespace is fenced to the same corpus fingerprint. Version provenance is preserved and invalid rows still fall back. The target legacy question returned five cited claims with a live hit in 459 ms. |
| BUG-19 | Valid quote typography could be rejected by the reference matcher | FIXED | `3f4f6a22a6497c3d4ba9261a3b32add82978327d` | Digit, separator and joiner normalization still returns a verbatim span in the selected chunk. Fabrications and numeric changes are rejected. Producer output can still fail valid evidence checks. |
| BUG-20 | Standalone assistant identity was missing from the local intent patterns | FIXED | `3f4f6a22a6497c3d4ba9261a3b32add82978327d` | Fixed assistant label, server dispatch bypass and suppression of the financial search banner for recognized identity prompts. The live DTO returned the exact fixed response in 380 ms without a cache or retrieval event. |
| BUG-21 (#148) | Job and income questions reportedly received greetings | FIXED in App; historical attribution and live acceptance pending | `f67a051` | Financial cues, including livelihood and part-time work, take precedence. Exact local greetings, identity questions and clear out-of-scope prompts receive fixed Persian replies without retrieval. Gateway greeting and identity labels fall back to RAG, and a Gateway scope rejection requires a recognized nonfinancial topic. Ambiguous inputs, timeouts and invalid JSON fall back to RAG. Python 3.11.3: `python3.11 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` (34 passed, including four routing regression tests with mocked Gateway and Worker). The 5B live witness returned two cited claims for the second-job query. |
| BUG-22 | Recognizable unrelated questions were submitted to financial retrieval | FIXED | `3f4f6a22a6497c3d4ba9261a3b32add82978327d` | Explicit standalone recipe, weather and match-result patterns are local. Mixed and financial prompts retain the financial path. |

### Delivery status by bug

| ID | Category | Requirement | Status |
| --- | --- | --- | --- |
| BUG-23 | 2 · Authentication | Remove the intermediate exit/login screen and Runner copy. Label the action «خروج از حساب کاربری», use the sign-in title «ورود به مشاور مالی» and return directly to sign-in. | FIXED · [6A Hotfix 2](reports/SPEC-V02-6A-HOTFIX-2-REPORT.md) |
| BUG-24 | 2 · Authentication | Enable Remember Me and verify sign-in/sign-out for the designated test account in Firefox. | FIXED in App · [Chrome and Firefox UI witness](reports/SPEC-V02-6A-HOTFIX-2-REPORT.md). Live sign-in/sign-out with the designated account remains unverified. |
| BUG-25 | 2 · Sessions | List active sessions with IP display and manually revoke a chosen session. | FIXED · [6A Hotfix 2](reports/SPEC-V02-6A-HOTFIX-2-REPORT.md) |
| BUG-26 | 3 · SPEC-V02-6 | Toggle the chat sidebar only by the explicit manual arrow. | FIXED · [6B witness](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-27 | 3 · Composer | Replace the red composer outline with the existing green focus treatment. | FIXED in `2604a4451a36c3eabf21764ce459d54c23739531` |
| BUG-28 | 3 · SPEC-V02-6 | Soft delete chats while retaining their data in PostgreSQL. | FIXED · [6B witness](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-29 | 4 · SPEC-V02-7 | Provide email-based forgotten-password recovery. | OPEN |
| BUG-30 | 4 · SPEC-V02-8 | Use simpler, friendlier wording while preserving citation requirements. | FIXED · live cited answer |
| BUG-31 | 4 · Infrastructure | Reassess the absence of AVX2 on the current Arvan CPU after the pilot. | DEFERRED |
| BUG-45 | Response policy · SPEC-V02-6E | Complete recognized standalone greetings, identity and nonfinancial topic prompts locally. Football rendered in 1.02 s. Financial and contextual prompts retain grounded retrieval. | FIXED |
| BUG-46 | Queue and message UX · follow-up to BUG-01 | Retain the bounded queue and render minute-scale guidance. A live same-owner admission returned ENGINE_BUSY with Retry-After 5. The UI rendered only minute copy when that response was replayed. | FIXED |
| BUG-47 | Sidebar folders · SPEC-V02-9 | Create, rename and delete owner-scoped folders. Move chats into and out of them, preserving conversations when a folder is deleted. | FIXED · [live Chrome](reports/SPEC-V02-9-CHAT-FOLDERS-REPORT.md#live-browser-and-cleanup) |
| BUG-48 | Account menu and archive · SPEC-V02-6E | Live account menu, Settings archive and Unarchive, Active Sessions, and CSRF-protected POST logout passed. | FIXED |
| BUG-49 | Sidebar ergonomics · SPEC-V02-6E | Live thin scrollbar, Load More scroll delta 0, and cursor traversal 20→23 without duplicates or 503. | FIXED |

### SPEC-V02-5C

SPEC-V02-5B closed its code and evidence gate at `fcab7a614e0298aa7a31fcd3c377ddd4808941f1`. Its live account proved the legacy cache hit, fresh cache miss and repeat hit, financial routing for the job question, and the 380 ms identity reply. Later reported review outcomes are tracked separately below. [5B evidence](reports/SPEC-V02-5B-CACHE-ROUTING-HOTFIX-REPORT.md)

| ID | Priority | Issue | Status | Fix commit |
| --- | --- | --- | --- | --- |
| BUG-32 | 1 · Grounded answers | Internal review surfaced in chat. The final public outcome is now a temporary technical failure and the existing single repair is time-bounded with explicit quotation and evidence instructions. | FIXED | `2604a4451a36c3eabf21764ce459d54c23739531` |
| BUG-33 | 1 · Memory | Follow-ups had a four-turn limit and depended on a separate provider rewrite. They now read up to ten grounded turns and use a bounded local rewrite with scoped synthesis history. | FIXED | `2604a4451a36c3eabf21764ce459d54c23739531` |
| BUG-34 | 1 · Cache | A history-bearing conversation disabled the shared cache for new independent questions. Intent now determines cache eligibility. | FIXED | `2604a4451a36c3eabf21764ce459d54c23739531` |
| BUG-35 | 2 · Sessions | Focus refresh could hide verified messages on temporary failures. Two backoff retries and an inline retry action preserve the verified view. Definitive denial still clears it. | FIXED | `2604a4451a36c3eabf21764ce459d54c23739531` |
| BUG-36 | 3 · Composer | Typing focus could be lost after sending. It now returns once the editor is available. | FIXED | `2604a4451a36c3eabf21764ce459d54c23739531` |

Live rollout of `fe3306663852863a56cb3f82637f267ca1c23a7a` confirmed History retries, composer focus, fourth-device eviction and a standalone cache hit inside an open thread. The exact debt question was already cached, so a new live write for that question was unobserved. The first follow-up returned three cited claims with one memory turn. The second used two memory turns and returned a public technical failure after one internal quote repair. The grounded example remains open as BUG-37.

| ID | Priority | Issue | Status | Evidence |
| --- | --- | --- | --- | --- |
| BUG-37 | 1 · Grounded follow-ups | A contextual request for an example can exhaust the one permitted repair on quote mismatch. The API returns a generic temporary error. | FIXED in 6C; historical 5C witness | Deployed `fe3306663852863a56cb3f82637f267ca1c23a7a`, [5C live matrix](reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md). |

Implementation status and live acceptance are tracked separately. [5C evidence](reports/SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md)

### SPEC-V02-6A release lock and remaining work

The annotated stable tag `v0.2.4-arvan-100users-stable` points to `f188cefa1bb44ccc664860b940f3237491e08bd7`. Release evidence for 6A is tracked in the [auth and sessions report](reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md).

| ID | Package | Issue | Status |
| --- | --- | --- | --- |
| BUG-38 | SPEC-V02-5C | Live cache write for the exact debt question could not be witnessed because the question already hit the cache in both threads. | FIXED · 6C fresh-miss/write/hit witness below |
| BUG-37 | SPEC-V02-5C | The contextual example exhausted quote repair and returned the public temporary failure. | FIXED · 6C grounded follow-up witness below |
| BUG-26 | SPEC-V02-6B | Toggle sidebar solely through the manual arrow. | FIXED · [live evidence](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-28 | SPEC-V02-6B | Soft delete chats while retaining their data in PostgreSQL. | FIXED · [live evidence](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-39 | SPEC-V02-6B | Offer Stop/Cancel for an in-progress send. | FIXED · [live evidence](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-40 | SPEC-V02-6B | Align cold-query polling and timeout presentation so interim state does not show a false no-answer. | FIXED · [live evidence](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-41 | SPEC-V02-6B | The sidebar offers more conversations after only two items. Size the initial list to the available viewport height and place the load-more action at the end of the list. | FIXED · [live evidence](reports/SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md#ماتریس-زنده) |
| BUG-29 | SPEC-V02-7 | Connect the password recovery entry to verified email delivery and SMTP. The 6A hotfix adds an in-form help disclosure. | OPEN |
| BUG-30 | SPEC-V02-8 | Simpler, friendlier wording with the citation requirement intact. | FIXED · live cited answer |
| BUG-31 | Infrastructure | Reassess the absence of AVX2 on the Arvan CPU after the pilot. | DEFERRED |

| ID | 6A correction | Code status | Commit |
| --- | --- | --- | --- |
| BUG-23 | Product login and logout return directly to the Keycloak entry; the staging fallback is a short retry screen. | FIXED in code | `80eddac3aeb9682afb22e938ada2aacd590362e6` |
| BUG-24 | Reproducible Keycloak Remember Me and 30/90-day remembered-session settings. The designated account and rollout checks remain open. | FIXED in code | `80eddac3aeb9682afb22e938ada2aacd590362e6` |
| BUG-25 | Owner-scoped active device inventory with CSRF-protected manual revocation. Live IdP deletion depends on the scoped service credential. | FIXED in code | `80eddac3aeb9682afb22e938ada2aacd590362e6` |


### SPEC-V02-6A-HOTFIX

The 6A release ran at `b863e6bbd2401261aa71d9137bd5744e2907d33e`. Live evidence at `3cf44e703da4bc694991ec1f87c690c11bc32873` confirmed the login labels, Remember Me, removal of Runner in the checked assets, and Product-only device revocation. Direct logout and IdP revocation remained open. [6A rollout](reports/SPEC-V02-6A-AUTH-SESSIONS-REPORT.md)

| ID | Proposed correction | Status |
| --- | --- | --- |
| BUG-23 | Encrypt the server-held logout hint and confirm sign-out inside chat. | Review |
| BUG-24 | Preserve native Keycloak autocomplete and Remember Me. Check error indicator placement and recovery help. | Review |
| BUG-25 | Require a valid IdP session identifier for new sessions. Add confirmed logout across devices. | Review |

[Hotfix evidence and open checks](reports/SPEC-V02-6A-HOTFIX-REPORT.md)

The hotfix rollout at `d404eee9c6fdb1c77130a469fe015cb786308a4d` exposed a UUID assumption in BUG-25. The live Keycloak session ID is an opaque 24-character value. The new login guard rejected it, and rollout recovery returned to the prior executable. BUG-23 and BUG-25 remain open for live acceptance. Live Chrome and Firefox confirmed the BUG-24 help disclosure and autocomplete, while the error icon still needs a rendering fix. [Rollout and diagnosis](reports/SPEC-V02-6A-HOTFIX-REPORT.md)

### SPEC-V02-6A-HOTFIX-2

| ID | Correction and live witness | Status | Release commit |
| --- | --- | --- | --- |
| BUG-23 | In-chat confirmation, cancellation and Escape preserved the current chat. Confirm issued the protected POST and returned directly to the login form. | FIXED | `f83724d0bf2b9fbcef487100d9c241aa79a70027` |
| BUG-24 | Chrome and Firefox confirmed the login error marker in its right gutter, both autocomplete attributes, Remember Me and the recovery help disclosure. | FIXED | `f83724d0bf2b9fbcef487100d9c241aa79a70027` |
| BUG-25 | Migration 014 and strict text validation support the exact 24-character Keycloak IDs and UUIDs. The modal proved 2/2 bindings, single revocation and logout from all devices. | FIXED | `f83724d0bf2b9fbcef487100d9c241aa79a70027` |

[Hotfix 2 evidence](reports/SPEC-V02-6A-HOTFIX-2-REPORT.md)

### SPEC-V02-6C pilot stabilization

The annotated stable tag `v0.2.6-arvan-100users-stable` points to `d5f8a9ba2e57b36158975d3fe303ea50857ee398`. Its baseline passed [CI #46971971743](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46971971743).

| ID | Priority or scope | Status | Evidence or remaining work |
| --- | --- | --- | --- |
| BUG-37 | 1 · Grounded follow-ups | FIXED · live API witness | A follow-up and a contextual example in the same conversation both returned cited answers (2 and 3 claims). The original rejected payload was unavailable. The synthetic replay tests quote repair and continued rejection of a bad quote. |
| BUG-38 | Cache | FIXED · live witness | A new controlled question missed, wrote one SQLite row, then hit on repeat. Exact cleanup restored the original 63/63 keys. |
| BUG-42 | History list availability | FIXED · live witness | Two historical 503s coincided with concurrent updates in `auth_l1.admit_session_fenced`. List reads retry one rolled-back conflict in a fresh transaction. Live cursor calls passed 24/24 and overlapping calls 16/16, with zero 503. |
| BUG-05 | Provider generation | FIXED in App · live acceptance pending | Polling and History distinguish an unusable generation response from an evidence gap and from a follow-up that needs clarification. The historical wrapped error lacks an upstream cause. |
| BUG-21 | Job and income routing | FIXED in App · live acceptance pending | Local social matches cover the whole message. The Gateway cannot turn an unmatched message into a greeting, and financial and ambiguous requests retain the RAG path. Historical origin remains unverified. |
| BUG-43 | Sidebar row actions | FIXED · [6D live browser witness](reports/SPEC-V02-6D-SIDEBAR-MENU-REPORT.md) | Pin, Rename, Archive and Delete are available in the row menu. |

[6C evidence](reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md)

### SPEC-V02-6C Hotfix 1

| ID | Priority or scope | Status | Evidence |
| --- | --- | --- | --- |
| BUG-44 | Live chat continuation | FIXED · live browser witness | A READY History result now settles the matching browser attempt and clears its checkpoint. The browser rendered three cited replies, cleared waiting and Stop, and enabled the next Send without navigation or reload. |

[Hotfix 1 evidence](reports/SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md#hotfix-1--browser-send-reconciliation)

### SPEC-V02-6D sidebar menu

Stable baseline `v0.2.7-arvan-100users-stable` points to `39ad04e68625708001ce208a6616ed8aa258e791`.

The locked annotated tag `v0.2.8-arvan-100users-stable` points to `e8bb5816ee85b2336bc5ed7509aa8d5261829f3a`. [6D code CI #47027880641](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47027880641) and [6D report CI #47030328673](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47030328673) passed.

| ID | Status | Evidence |
| --- | --- | --- |
| BUG-43 | FIXED · live browser witness | Pin/Unpin, Rename, Archive/Unarchive and soft Delete passed on Arvan. The pinned list paged 20→23 without duplicates or 503, and the composer continued after a cited contextual answer. |

[6D deployment and live evidence](reports/SPEC-V02-6D-SIDEBAR-MENU-REPORT.md)

### SPEC-V02-6E routing evidence

BUG-21 remains open for historical attribution. The exact second-job question rendered a cited financial result from the live cache in 1.45 seconds. Its contextual follow-up used fresh retrieval and rendered a cited answer in 66.81 seconds. The dispatcher regression covers second-job, debt and financial-literacy routing.

[6E deployment and browser evidence](reports/SPEC-V02-6E-UX-FASTGATE-ACCOUNTMENU-REPORT.md)

### SPEC-V02-8 router, retry and account settings

The annotated stable baseline `v0.2.9-arvan-100users-stable` points to `acf13500b55bca98e0126fc1da30a89710645b18`.

| ID | Scope | Status |
| --- | --- | --- |
| BUG-50 | Retry a failed answer in place on the existing user message and retain a single question after reload. | FIXED · live Chrome |
| BUG-51 | Verified account identity in the footer and a multi-section account settings dialog. | FIXED · live Chrome |

[Deployment and browser evidence](reports/SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md). The expanded scope router bypassed retrieval for the presidential query. The expanded routing behavior is verified. The original deployment missed the under-3-second browser target (3.85–4.04 s). The Polish follow-up below met it. A fresh contextual financial answer retained citations and rendered in 46.39 s. BUG-21 remains open for historical attribution.

The deployed SPEC-V02-8 Polish follow-up verified the account footer, separate Plan, Profile and Personalization, three Settings tabs, and independent Support in live Chrome. It also replaced the wait text with «در حال بررسی پرسش...». The exact presidential question rendered locally in 1.18 s on a fresh conversation and 1.36 s with history, meeting the browser latency target without reranker activity. All 66 pre-deploy cache keys were preserved. [Polish evidence](reports/SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md#polish-follow-up)

### SPEC-V02-9 chat folders

Stable baseline `v0.2.10-arvan-100users-stable` points to `9f1daad2ca82116798393e4d312245104691b1e8`. BUG-47 passed live create, rename, move in and out, reopen and delete with chat retention. The witness also passed Pin, Rename, Archive, unarchive, soft Delete, 20→24 cursor pagination and the prior account, Settings, Support and scope routing flows. [Deployment and browser report](reports/SPEC-V02-9-CHAT-FOLDERS-REPORT.md)

### Account identity and local UI verification

BUG-51 displays the validated OIDC display name when present and falls back to the validated account username. The loopback Chrome regression checks both variants, reload, logout, session and cookie clearance, and redirection to sign-in when revisiting History after logout. Expired sessions close account panels and discard the previous owner’s History view.

## فاز ۴ / برش ۱۴

| شرح باگ | علت ریشه‌ای | راه‌حل | تست تأیید |
| --- | --- | --- | --- |
| مودال اکسل پس از ثبت باز می‌ماند | callback موفقیت فقط بازخوانی داده را فراخوانی می‌کرد و فقط برای بعضی هدف‌ها اجرا می‌شد | هر تأیید موفق مودال را می‌بندد، Toast نشان می‌دهد و دادهٔ نمایان را بازخوانی می‌کند | Chrome با فایل XLSX واقعی، بسته‌شدن مودال و مبلغ ذخیره‌شده را بررسی کرد |
| کشوی ویرایش پس از ذخیره باز می‌ماند | فرم پایه و ویرایشگر ترازنامه مسیرهای ذخیرهٔ جداگانه و بدون بستن کشو داشتند | هر دو مسیر موفق کشو را می‌بندند و رویداد تازه‌سازی پرونده را منتشر می‌کنند | Chrome ذخیرهٔ کشو، پیام تأیید و پاسخ API پروفایل را بررسی کرد |
| اعداد خام و خواندن دشوار مبالغ | ورودی‌های جداگانه مقدار خام API را مستقیماً نمایش می‌دادند | ورودی مشترک مقدار نمایشی گروه‌بندی‌شده، معادل تومان و اسلایدر همگام ارائه می‌دهد | تست وب ارقام فارسی و ریال را آزمود؛ Chrome تایپ، اسلایدر و مقدار ذخیره‌شده را بررسی کرد |
| فهرست طولانی جای گزینه‌های مالی سایدبار را تغییر می‌داد | ارتفاع حاصل از چت‌ها فضای ناوبری مالی را مصرف می‌کرد | پوشه‌ها و گفت‌وگوها سقف ارتفاع متناسب با صفحه و اسکرول داخلی دارند؛ مرز ظریف جای ناوبری مالی را مشخص می‌کند | آزمون پوستهٔ وب و Chrome، اسکرول فهرست بلند و ماندن ناوبری در نما را بررسی کردند |
| «تحلیل در چت» فقط پیش‌نویس می‌ساخت | callback متن را در کامپوزر می‌گذاشت و ارسال را آغاز نمی‌کرد | پیام تحلیل در گفت‌وگوی تازه ارسال می‌شود؛ پیش‌نمایش آخرین آزمون، داشبورد و شکاف‌ها را با سه گام جمع‌بندی می‌کند | pytest محتوای تحلیل و دقیقاً سه گام را سنجید؛ Chrome یک ارسال خودکار در گفت‌وگوی تازه را تأیید کرد |
| دادهٔ شخصی از چت به پرونده منتقل نمی‌شد | استخراج مبلغ برای محاسبه، قرارداد پیشنهاد و تأیید جداگانه نداشت | پیشنهاد مالک‌محور به نسخهٔ پروفایل مقید است، تأیید تکراری یک بار ذخیره می‌شود و پرسش فرضی پیشنهاد نمی‌سازد | pytest جداسازی مالک، نسخهٔ منقضی و ثبت تکراری را بررسی کرد؛ Chrome وضعیت قبل و بعد از تأیید را سنجید |
| «سلام» گاهی به مسیر موتور دانش می‌رفت | درگاه روی بعضی پاسخ‌ها پرچم ایمنی ناسازگار می‌گذاشت و مسیر بدون مدل هم به پاسخ دانشی می‌افتاد | قرارداد پرچم در پیش‌نمایش روشن شد و خوش‌آمد کوتاه برای «سلام» در حالت تنزل تعریف شد | ماتریس pytest و آزمون درگاه واقعی در اصلاح پیشین |
| پنل عضو امکان تعویض نقش داشت | پوستهٔ مشترک نقش آزمایشی را با انتخابگر و کوکی تغییر می‌داد | پنل‌های مستقل پیش‌نمایش و کنترل نقش با نشست و `coach-access` امضاشده در production | آزمون مسیرها، مبدأ درخواست و بازکردن چهار پنل در Chrome |
| مدل محلی پس از اجرای لانچر متصل نمی‌شد | دادهٔ پیکربندی سرویس و قالب احراز هویت Arvan به فرایند پیش‌نمایش نمی‌رسید | بارگذاری فایل محلی خارج از Git با مجوز `0600` و پشتیبانی از طرح احراز هویت درگاه | اجرای ایزولهٔ لانچر با درگاه واقعی و بررسی چهار پاسخ بدون نمایش اعتبارنامه |

## فاز ۴ / تثبیت سرتاسری پس از برش ۱۴

| شرح باگ | علت ریشه‌ای | راه‌حل | تست تأیید |
| --- | --- | --- | --- |
| فرم‌های مالی و کاربرگ ارتفاع و رفتار اسکرول متفاوت داشتند | کشو و مودال‌ها ظرف مشترک برای هدر، محتوا و دکمهٔ ثبت نداشتند | `UnifiedModal` برای ویرایش مالی، اکسل و کاربرگ‌ها، با سقف `88dvh`، اسکرول بدنه و دکمه‌های ثابت | Chrome مرکز پنجره و قرار گرفتن هدر و فوتر در قاب را برای هر سه فرم بررسی کرد |
| مبلغ خرید حروف می‌پذیرفت و خطاهای اعتبارسنجی ممکن بود انگلیسی باشند | فیلتر خرید از ورودی متنی عمومی استفاده می‌کرد و بعضی فرم‌ها متن خام سرور را نمایش می‌دادند | `MoneyField` مبلغ معتبر را جدا و گروه‌بندی می‌کند؛ نگاشت مرکزی وضعیت‌ها را به متن فارسی تبدیل می‌کند | Chrome ورودی «یغا» را رد کرد و ثبت مبلغ معتبر را سنجید. تست وب نگاشت خطا را بررسی می‌کند |
| ویزارد ۲۴سؤالی پس از حرکت بین سؤال‌ها در خطای ۴۲۲ می‌ماند | روتر قدیمی پیش‌نمایش پیش از روتر بسته‌ها با درخواست `pack_code` تطبیق می‌کرد. یک خطا نیز صف ذخیره را دائماً متوقف می‌کرد | روتر بسته‌ها ابتدا ثبت می‌شود. کلید و گزینهٔ معتبر هر پاسخ پیش از ارسال بررسی می‌شوند. تغییر سؤال خطا را پاک و ذخیرهٔ مجدد ممکن می‌کند | Chrome سؤال ۱ تا ۳، بازگشت، ذخیرهٔ پیش‌نویس و دیده‌شدن دکمهٔ بازگشت را تأیید کرد |
| تحلیل آزمون کاربر را از گزارش به چت می‌فرستاد | تحلیل فقط به‌صورت یک پیام خودکار تعریف شده بود | کارت «تحلیل و جمع‌بندی وضعیت» و ارسال گزارش از همان داشبورد یا ارزیابی، با مسیر موجود بررسی متخصص | Chrome کارت ارزیابی و دریافت تأیید ثبت پرونده را سنجید |
| «ثبتش کن»، «تومن» و صورت‌های بدون نیم‌فاصله پیشنهاد ثبت نمی‌ساختند | استخراج‌گر ساختار نوشتاری محدود و حساس به فاصله و املا داشت | نرمال‌سازی املا و فاصله و پذیرش دستور کامل و صریح ثبت. پرسش فرضی به دادهٔ پرونده دسترسی ندارد | تست endpoint جملهٔ دقیق درآمد ۴۵ میلیون، صورت محاوره‌ای و نبود کارت ثبت برای متن فرضی |
| سؤال فرضی با مدل فعال گاهی به پیام نیاز به موتور دانش می‌رسید | رد شدن خروجی دسته‌بندی یا انتخاب ابزار شخصی، مسیر تولید توضیح عمومی را قطع می‌کرد | پرسش فرضی و حالت قطع اتصال از دادهٔ پرونده جدا می‌شوند. مدل پیکربندی‌شده برای توضیح عمومی به کار می‌رود و خطای مدل پیام فارسی مستقل دارد | pytest حالت تنزل روتر و قطع اتصال را پوشش داد. پاسخ فارسی همان سؤال نمونه از درگاه واقعی نیز بررسی شد |
| راهنمای تکمیل فرم‌ها و آزمون‌ها پراکنده بود | هر بخش متن و جای ویدیوی مستقل داشت یا راهنما نداشت | کارت راهنمای بازشونده با مثال فارسی و لینک اختیاری آپارات و جایگاه آماده | Chrome آزمون، ویرایش مالی و کاربرگ خرید را با راهنمای یکسان باز کرد |

## فاز ۴ / بازبینی مرورگر پس از برش ۱۴

| شرح باگ | علت ریشه‌ای | راه‌حل | تست تأیید |
| --- | --- | --- | --- |
| پیشنهاد ثبت چت به شکل فرم چندکادری باقی می‌ماند | حالت‌های در انتظار و تأییدشده یک ساختار مشترک داشتند | نوار جمع‌وجور با تأیید و انصراف، و نوار سبز متنی پس از ثبت | Chrome انصراف بدون تغییر پرونده و سپس ثبت موفق و حذف دکمه‌ها را سنجید |
| پرسش فرضی با «گر» یا ارجاع به شخص سوم کارت سه صندوق می‌گرفت | پس از ورود به طبقه‌بندی، ابزار مالک هنوز قابل انتخاب بود | قاب زبانی فرضی مستقیماً به پاسخ آموزشی مدل در پیش‌نمایش می‌رود. نمونهٔ تقسیم از مبلغ صریح با محاسبه‌گر قطعی ساخته می‌شود | آزمون endpoint برای پنج صورت زبانی و هر دو وضعیت اتصال پرونده، Chrome و درگاه واقعی برای عبارت «گر درآمد کسی ۴۵ میلیون تومان باشد چطور پس‌انداز کند؟» |
| اسلایدر و جزئیات بانکی فرم را بلند و نامتقارن می‌کردند | کنترل کشیدنی مستقل از ورودی بود و اطلاعات اختیاری همیشه باز بودند | چیپ‌های مبلغ، گزینه‌های هدف ماهانه و جزئیات بانکی جمع‌شده. گزینهٔ ۱۲ ماه به‌دلیل سقف ۹ماههٔ فعلی غیرفعال است | Chrome افزودن ۵ میلیون، انتخاب ۹ ماه و نبود اسلایدر را بررسی کرد |
| نتیجهٔ فیلتر خرید ستونی و دارای دکمهٔ ارجاع اضافی بود | نتیجه از چیدمان پیش‌فرض کارت چت و بخش مشترک ارجاع استفاده می‌کرد | تیتر بالای نتیجه، سه ستون هم‌عرض برای هزینه‌فرصت و جریان محاسبه و ذخیره | Chrome عرض ستون‌ها و نبود ارجاع در پنجرهٔ خرید را سنجید |
| سلامت خالی قرمز و نمودار نقدی و تحلیل فشرده بود | نمایش سلامت فقط به امتیاز محاسبه‌شده وابسته بود و اندازهٔ ثابت، متن را محدود می‌کرد | وضعیت تکمیل‌نشده برای پروندهٔ صفر و بدون آزمون، نوار نقدی ۶پیکسلی و چیدمان خوانای تحلیل | تست وب وضعیت خنثی و Chrome نمای داشبورد را بررسی کردند |
| ویزارد از سؤال بی‌پاسخ عبور نمی‌کرد و خروج ناخواسته بود | اعتبارسنجی پیش از جابه‌جایی انجام می‌شد و چک‌پوینت خروج وجود نداشت | ناوبری آزاد، ذخیرهٔ بی‌صدا، اعتبارسنجی در ثبت و پنجرهٔ خروج. خروج بدون ذخیره پاسخ‌های ابتدای نوبت را با همان نسخهٔ پیش‌نویس بازمی‌گرداند | Chrome ناوبری، خطای ثبت ناقص و هر سه انتخاب خروج را با PostgreSQL سنجید |
| نمودار و نتیجهٔ خودآزمایی ۲۴سؤالی قابل تفسیر نبود | نمودار از تک‌سؤال‌ها به‌عنوان محور استفاده می‌کرد | شش محور بر پایهٔ میانگین‌های API، شش کارت درصدی و گزارش شامل قوت‌ها، اصلاحات و اقدام‌های پیشنهادی | Chrome هر ۲۴ سؤال را ثبت و وجود شش محور و شش کارت را تأیید کرد |

## فاز ۴ / منطق پرونده، ارزیابی و برنامهٔ اقدام

| شرح باگ | علت ریشه‌ای | راه‌حل | تست تأیید |
| --- | --- | --- | --- |
| با خالی شدن تاریخچه خط سایدبار بالا می‌رفت و برخی صفحات مالی اسکرول داخلی داشتند | ارتفاع تاریخچه تابع محتوا بود و خلاصهٔ ارزیابی و جدول بدهی ظرف اسکرول جداگانه داشتند | ارتفاع تاریخچهٔ سایدبار ثابت شد. داشبورد، ارزیابی و اقدام‌ها یک کانتینر اسکرول صفحه دارند | در Chrome ارتفاع بخش تاریخچه و مکان خط با فهرست خالی و پر مقایسه شد. سبک اسکرول فرزندان سه صفحه نیز بررسی شد |
| برای تغییر یک مبلغ باید کل فرم مالی باز می‌شد | ویرایش جریان نقد، صندوق‌ها و ترازنامه یک نقطهٔ ورود و بدنهٔ مشترک داشت | سه دکمهٔ ویرایش موضعی و پنجرهٔ مشترک با فیلدهای متناسب. اقساط ردیف‌بندی‌شده در جریان نقد از مبالغ همان ردیف‌ها ویرایش می‌شوند | Chrome هر سه پنجره را باز کرد و ثبت جریان نقد، هدف صندوق و یک ردیف بودجه را از API بررسی کرد |
| تحلیل داشبورد و آزمون از محتوای مرجع جدا و فشرده بود | دو صفحه از بلوک مشترک چهارستونه استفاده می‌کردند | خلاصهٔ مبتنی بر داده در داشبورد و خلاصهٔ ارزیابی کنار نمودار. گزارش کامل هر بخش در مودال باز می‌شود | Chrome متن خلاصه، عنوان‌های تحلیلی و باز شدن گزارش را سنجید |
| خودارزیابی یک‌سؤالی به‌صورت آزمون در کاتالوگ بود | کاتالوگ همهٔ بسته‌های منتشرشده را بدون توجه به کاربرد نمایش می‌داد | انتخاب پله از کارت داشبورد و ثبت به‌صورت پیش‌نویس نسخه‌دار برای تغییر مجدد | Chrome ذخیرهٔ پله و نبود بسته در کاتالوگ را بررسی کرد |
| آزمون سلامت و سواد مالی برای عضو نمونه نتیجهٔ جعلی صفر داشت | seed برای همهٔ اعضای مصنوعی ارزیابی تکمیل‌شده می‌ساخت | seed این ردیف را برای عضو نمونه نمی‌سازد. روی پایگاه موقت نشانه‌گذاری‌شده فقط ردیف قدیمی منطبق با شناسه، پاسخ‌ها، نتیجه و وضعیت زمانی seed پاک می‌شود | pytest ایجاد مجدد، پاک‌سازی seed قدیمی، حفظ نتیجهٔ صفر واقعی و گزارش HR را بررسی کرد. Chrome وضعیت «شروع نشده» را تأیید کرد |
| سؤال‌های رضایت شغلی عنوان‌های کوتاه بودند و ورودی دقت کافی نداشت | متن نسخهٔ پایه همان نام محور بود و ذخیرهٔ پیش‌نویس فقط گام‌های پنج‌تایی را می‌پذیرفت | شش پرسش خوانا برای همان نسخه، چیپ‌های امتیاز، ورود عدد صحیح ۰ تا ۱۰۰ و گزارش شش‌محوره | Chrome متن هر شش سؤال و ثبت امتیاز ۸۷ و نمایش آن در گزارش را سنجید |
| دستورهای «درامد… میلیونه» و «… تومنه ذخیره کن» پردازش نمی‌شدند | استخراج‌گر نسبت به املا، فعل ثبت و پسوند محاوره‌ای حساس بود | نرمال‌سازی محاوره و استخراج پشتیبان با مدل برای ابزار ثبت شخصی. مقدار مدل با تنها عبارت مبلغ صریح همان پیام تطبیق داده می‌شود | pytest سه عبارت واقعی، پذیرش مقدار مطابق و رد مبلغ تغییرکردهٔ مدل را سنجید |
| اولویت بر اساس عنوان اقدام باز بود و پیشرفت برنامه دیده نمی‌شد | اولویت از فهرست کارها می‌آمد و تکمیل هر اقدام فقط وضعیت تیک را عوض می‌کرد | اولویت به‌ترتیب از کسری نقد، شکاف صندوق، ضعیف‌ترین محور یا شروع آزمون می‌آید. برنامه نوار پیشرفت و اثر اقدام دارد | Chrome جابه‌جایی اولویت پس از ذخیره و به‌روز شدن پیشرفت پس از تیک را بررسی کرد |

## فاز ۴ / برش ۱۵

| شرح باگ یا نیاز | علت | راه‌حل | تست تأیید |
| --- | --- | --- | --- |
| نوار اسکرول داشبورد و صفحات مالی کنار کارت‌ها و دور از لبهٔ پنجره قرار می‌گرفت | عرض محدود و اسکرول روی یک ظرف مشترک اعمال شده بود | اسکرول در پوسته روی لایهٔ تمام‌عرض قرار گرفت. ظرف کارت‌ها فقط عرض نمایش را محدود می‌کند و ارتفاع طبیعی دارد | ماتریس Chrome مختصات چپ هر پنج صفحه، نبود اسکرول داخلی و مالکیت حاشیهٔ بیرونی کارت‌ها و اسکرول همان عنصر را می‌سنجد |
| افزودن آموزش ممکن بود حساب کاربری را از قاب بیرون ببرد | ارتفاع تاریخچه برای سه گزینهٔ مالی تنظیم شده بود | ناحیهٔ ثابت تاریخچه روی ۳۸٪ ارتفاع viewport با حداقل ۲۰۰ پیکسل تنظیم شد و بج پیشرفت کنار گزینهٔ چهارم اضافه شد | Chrome مختصات خط را با صفر و شش گفت‌وگو مقایسه می‌کند و دیده‌شدن حساب را می‌سنجد |
| نتیجهٔ ارزیابی به مسیر تمرین قابل پیگیری وصل نبود | درس، آزمونک و پیشرفت ماندگار تعریف نشده بود | شش ماژول با مثال تومانی، ویدیوی اختیاری آپارات و پیوند به آزمون یا کاربرگ واقعی. پیشنهاد درس از کسری نقد، شکاف صندوق یا محور ارزیابی به‌دست می‌آید | pytest اولویت، پاسخ معتبر و ثبت ماندگار را پوشش می‌دهد. Chrome قبولی، به‌روزرسانی بج و هر دو نوع پیوند را می‌سنجد |
| تکمیل آموزش قابل گواهی و استعلام نبود | دادهٔ جداگانه برای گواهینامه و احراز شرایط وجود نداشت | میگریشن افزایشی ۰۲۷ دو جدول مالک‌محور با RLS اضافه کرد. صدور پس از قبولی شش آزمونک و ثبت یک ارزیابی اصلی، برای هر مالک یک‌بار انجام می‌شود. استعلام با کد، تاریخ و امتیاز در نشست معتبر انجام می‌شود | pytest منع صدور زودهنگام، جداسازی مالک و یکتایی و تکرار صدور را بررسی می‌کند. Chrome صدور، استعلام و خروجی PDF را می‌سنجد |

## مربی هوشمند چنددوره‌ای و پوستهٔ نهایی

| شرح باگ یا نیاز | علت | اصلاح | معیار تأیید |
| --- | --- | --- | --- |
| سایدبار فضای زیادی می‌گرفت و اسکرول‌بار خاکستری دیده می‌شد | پوسته حالت آیکونی و تمرکز سراسری نداشت | ستون آیکونی ۶۰پیکسلی با ذخیرهٔ ترجیح، کشوی زیر ۱۰۲۵ پیکسل، حالت تمرکز و مخفی‌سازی نمای اسکرول‌بار همراه با حفظ پیمایش | اندازه‌گیری عرض و اسکرول و بررسی کشو در Chrome |
| آموزش به فهرست تک‌دوره و درس‌های مودال محدود بود | پیشرفت و گواهی به الگوی شش ماژول وابسته بود | دو دورهٔ مستقل با ۸ و ۵ فصل، پیش‌آزمون، آکاردئون، نمای خطی/مربعی، درس و آزمون با لینک مستقیم و ویدیوی تمام‌صفحه | اجرای مسیر هر دو دوره در مرورگر و ثبت در PostgreSQL |
| چت مسیر یادگیری دقیق ارائه نمی‌داد | دادهٔ درس در پاسخ و ناوبری وجود نداشت | پاسخ آموزشی با مسیر معتبر دوره، فصل و درس، خواندن اختیاری پرونده و پیشنهاد صریح ثبت با تأیید | تست مسیر فصل بدهی، باز شدن لینک درس و جداسازی دادهٔ کاربران |
| گواهی برای یک دوره قابل صدور بود | رکورد گواهی فقط به مالک وابسته بود | میگریشن افزایشی ۰۲۸ برای پیشرفت و گواهی هر دوره، همراه با استعلام و اعتبار گواهی‌های قبلی | تست صدور پس از تکمیل، استعلام بدون افشای نام و جداسازی RLS |
