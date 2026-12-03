# SPEC-V02-6E — Fast replies and account menu

## Baseline and implementation

The stable tag `v0.2.8-arvan-100users-stable` remains on `e8bb5816ee85b2336bc5ed7509aa8d5261829f3a`. Work began from the backlog commit `0179fafb49c31c9c52cdc4356401ad6dff1d0d76` on `phase3/completion`.

- **BUG-45 and BUG-21.** The previous football rule matched a narrowly worded match-result question. The reported “درباره فوتبال برای حرف بزن” did not match and entered retrieval. The existing App dispatch now recognizes bounded standalone topic requests and simple greetings or assistant identification. Valid local replies use the existing durable conversational result through signed History. Financial and mixed phrases, unknown requests, and financial-context follow-ups retain the existing RAG path and citation contract. The exact second-job, financial-literacy and debt prompts were exercised at the dispatcher boundary.
- **BUG-46.** The existing short Retry-After value stays available to HTTP clients. The browser gives minute-scale guidance for busy admission. When the server supplies a minute-scale delay, the BFF and History client retain it and the displayed minutes round upward. Queue limits and signed admission stay in force.
- **BUG-48.** The active list is the sole sidebar view. The RTL account popover groups Settings, Active Sessions and Logout. Settings owns a separate paginated archive with Open, Unarchive and the existing confirmed Soft Delete. The logout action uses the existing confirmed POST.
- **BUG-49.** The list scroll lane uses a thin scrollbar and the Load More control remains within that lane. Existing disabling of scroll anchoring is preserved.

## Checks and CI

Final local Web typecheck, lint, build and Node 159/159 passed. The local History suite passed 17/17 and dispatch suite 27/27. The targeted turn-policy pytest passed 20/20. Hosted CI ran the full turn-policy, signed API and cross-browser suites.

[Initial CI #47034975054](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47034975054) found that the browser's busy fixture lacked the full Product v1 error envelope. The browser had correctly rejected that fixture as unknown. The contract-shaped fixture and bounded BFF forwarding passed on `f11cd06404827c065c53bae548e24023f194cdef`, [code CI #47035425700](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47035425700), 7/7 and Trivy 0 Critical / 0 High in both API and Web.

## Arvan rollout

The six changed runtime files were staged from the green code SHA after comparison to the active source baseline. `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` returned zero. Five services were active. The public probes returned 50/50 login and 50/50 capabilities HTTP 200. Private mTLS and #143 passed. Logout GET returned 405. Protected hashes and 0600/0440 permissions matched. Schema witnesses for 012–016 were present. The worker remained INT8 with `fresh_reranker_pairs=100` and `Gemini-2.5-Flash-lite`. The same 63/63 cache keys were present after deploy. The designated account was excluded from testing.

## Browser evidence

The witness used a new disposable account at `https://ragfinance.ir`. It left the designated account outside its scope and selected an existing valid cached financial question using read-only SQLite checks.

| Witness | Observation |
| --- | --- |
| Football | “درباره فوتبال برای حرف بزن” rendered the scope reply in 1.02 s, with no red error or waiting state. The trace produced no retrieval-cache event |
| Financial route | “برای شغل دوم چه پیشنهادی داری؟” rendered a cited financial result in 1.45 s. The trace recorded a standalone cache hit. The follow-up in that same conversation used fresh retrieval and rendered a cited answer in 66.81 s. Send enabled afterward without reload or thread reselection |
| Account | The RTL popover opened above the avatar button. Settings and Active Sessions opened their respective dialogs. An archived row appeared only inside Settings, then returned to the active list after Unarchive |
| Scroll and 6D | Computed scrollbar width was thin. Load More preserved its scroll offset (delta 0). Cursor traversals returned 16/16 HTTP 200 and 23 unique rows across 20 + 3. Pin and title survived reload, Unpin restored order and soft Delete returned 200 then detail 404. One tombstone and one original message remained. Focus returned to the composer |

The current live result for the second-job query confirms grounded routing for BUG-21. The source of the historical misroute remains unverified.

`python3 -B /tmp/rag-6e-browser.py` exited zero. A second signed request under the same disposable owner during one admitted contextual turn returned real `503 ENGINE_BUSY` and `Retry-After: 5`. The harness stopped the admitted turn and confirmed the neutral browser notice, one cancelled database attempt and worker completion. It then replayed the captured error to the browser's Send path, without an additional production write. The UI displayed “چند دقیقهٔ دیگر” and no “۵ ثانیه”. Other owners' queue capacity was not filled for the witness.

The real logout menu submitted the protected POST, returned HTTP 303 and resolved to the Keycloak login form (HTTP 200). Direct GET returned 405. After logout Keycloak deletion returned 204 and lookup 404. Verification showed zero scoped Product rows, SQLite answers, quota and attempts, and aliases. The complete response-cache key set exactly matched the 63-key pre-run set under read-only comparison. Supervisor acceptance remains separate.
