# SPEC-V02-6D — Sidebar menu

## Baseline and implementation

The stable annotated tag `v0.2.7-arvan-100users-stable` points to `39ad04e68625708001ce208a6616ed8aa258e791`. The mission branch is `phase3/completion`.

- Migration 016 adds nullable pin and archive timestamps and an owner-scoped partial index. Rename uses the original title, trimmed and bounded to 120 Unicode characters. Existing rows get null metadata. The update grants cover only the two new columns, in addition to the prior title grant. Existing RLS and soft deletion govern the same conversation row.
- The four-action RTL sidebar menu reuses the context menu and delete confirmation. The active and archived views share the same bounded paging implementation. Rename is plain text from the input through rendering.
- Sidebar writes use a signed owner-scoped Product request with same-origin CSRF validation at the BFF. Foreign and deleted conversation mutations return 404. Archive preserves messages and does not change the soft-delete state.
- Sidebar cursors are bound to owner, view and limit. They sort by descending pin time, creation time and ID and use a creation-time watermark. Local Pin and Archive changes restart list pagination. The existing Product v1 response and cursor remain available to legacy signed clients. Sidebar keysets represent the current view across requests. They do not retain an MVCC snapshot for independent concurrent reorder or archive operations.

## Local and hosted verification

`npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159/159), `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py` (17/17), browser script syntax, and `git diff --check` passed. PostgreSQL and browser integration use the hosted environment.

[Initial CI #47027432934](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47027432934) passed six jobs and both image severity gates. The new signed test sorted after the fixture's HTTPS callback switch and failed before the route was tested. It was moved ahead of that switch. The deployed commit `f656c0770edd60b7d25c6c73e1685103b835fa1a) passed [CI #47027880641](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47027880641), 7/7 and Trivy 0 Critical / 0 High for both images. Hosted tests cover idempotent migration apply, rollback, restored PG16/17 databases, signed owner and filter isolation, and the menu through the BFF including rejection without CSRF.

## Arvan rollout

Only the changed runtime files and additive migration were staged after matching the executable baseline. Migration 016 was applied under `history_migrator` with bounded locks and statement time. Both columns and the index were verified. The standard `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` returned zero. Migrations 012–015 retained their pinned bytes and schema witnesses.

All 5 services were active. The public probes returned 50/50 login and 50/50 capabilities HTTP 200. Private mTLS and #143 passed, including logout GET 405. Protected hashes and 0600/0440 modes matched. The active INT8 model file, `fresh_reranker_pairs=100` and `Gemini-2.5-Flash-lite` were confirmed. The cache key intersection was 63/63 before and after deployment. The designated account was outside the fixture scope.

## Live browser and API matrix

`python3 -B /tmp/rag-6d-browser.py` completed on `https://ragfinance.ir` under a unique temporary account.

| Check | Result |
| --- | --- |
| Menu | Exactly four actions. The menu rectangle fit the viewport. Escape and an outside pointer click dismissed it |
| Pin and Unpin | Pin moved the oldest fixture conversation to the top and survived reload. Unpin restored creation order. PostgreSQL confirmed both timestamp states |
| Rename | The title was trimmed, displayed immediately and survived reload. PostgreSQL matched the saved text |
| Archive and Unarchive | The row moved between active and archived views. PostgreSQL confirmed archival timestamp set and cleared |
| Delete | The same dialog confirmed deletion. Mutation HTTP 200, subsequent detail HTTP 404. One tombstone and one original message remained. Focus returned to the composer |
| Paging | Eight complete signed traversals returned 16/16 HTTP 200, 20 + 3 rows, 23 unique IDs, pinned conversation first. The sidebar Load More displayed all 23 and accordion behavior passed |
| 6C continuity | The warm answer and contextual example both rendered cited output. The next draft enabled Send with exactly two POSTs and no reload or conversation reselection between answers |

The first harness attempt did not produce its setup or cleanup receipt. An independent Keycloak query later found zero remaining accounts with the dedicated 6D prefix. The next attempt verified the menu and Pin/Unpin, then the harness timed out when its Enter simulation did not submit the rename. Its cleanup succeeded. The final run focused and selected the rename input explicitly and used the Save button. The hosted Chromium test exercises Enter submission.

The warm answer rendered in 1.53 seconds. During the contextual example, headless Chrome reported document visibility hidden after the earlier reloads and the browser stopped issuing status polls. A same-origin read showed the completed cited result in History. DevTools focus emulation returned document visibility to visible and recovery rendered the result and unlocked the composer, without reload or thread reselection. The 328.23-second end-to-end witness includes that hidden interval. The test did not change application state through the diagnostic read.

Keycloak deletion returned 204 followed by 404. Product data, scoped SQLite answer, quota and attempts, and aliases were cleared. The exact read-only response-cache key set matched the 63-key baseline. The designated account was not contacted. Scope remaining for review is independent concurrent reordering across an existing cursor, which has no persisted multi-request snapshot. Supervisor acceptance remains separate.
