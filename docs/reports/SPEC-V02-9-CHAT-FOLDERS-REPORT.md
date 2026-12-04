# SPEC-V02-9 chat folders

The starting point was stable tag `v0.2.10-arvan-100users-stable` at `9f1daad2ca82116798393e4d312245104691b1e8` on `phase3/completion`. The implementation is `12c22c26c2eda31e3f53470d54040540978f00e9`. [Implementation CI #47189332642](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47189332642) passed 7/7. Trivy reported 0 Critical and 0 High for both images.

## Issue #83 — historical image scan reconciliation

| Image | Evidence for the tracked image path |
| --- | --- |
| API | The isolated build from `infra/phase3_l1/Dockerfile.api` reported **0 CRITICAL / 0 HIGH** for `12c22c26c2eda31e3f53470d54040540978f00e9` in [run 47189332642](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/47189332642). The earlier 2 CRITICAL / 49 HIGH count describes the pre-hardening image. [P3-11 baseline](SPEC-P3-11-app-gates-closure-and-nb23-pin.md#verification-and-disposition) · [P3-12 rebuild](SPEC-P3-12-image-hardening-and-ci-green.md#verification) |
| Web | The isolated build from `infra/phase3_l1/Dockerfile.web` reported **0 CRITICAL / 0 HIGH** for the same SHA and run. The earlier 1 CRITICAL / 48 HIGH count describes the pre-hardening image. [P3-12 rebuild](SPEC-P3-12-image-hardening-and-ci-green.md#verification) |
| PostgreSQL | The historical PR84 lab scan recorded 140 HIGH+CRITICAL findings. The Keycloak Compose file pins a PostgreSQL image for the IdP database. This report has no current-image scan receipt for that configured image or for the Product database. [Historical lab receipt](../../coordination/integration/APP_ONLY_SECURITY_RESIDUAL_AND_CAPACITY_20261125.md) · [Keycloak Compose](../../infra/arvan-staging/keycloak.compose.yml) |
| Keycloak | The historical PR84 IdP scan recorded 6 HIGH+CRITICAL findings. The tracked Compose image uses the same pinned digest as the PR84 scanner's IdP reference. A current scan and disposition for those findings are unverified. [PR84 scan targets](../../scripts/phase3/f3_lab_image_supply_chain.sh) · [Keycloak Compose](../../infra/arvan-staging/keycloak.compose.yml) |
| Worker | The rollout builds a separate image from `infra/nb23-v4/Dockerfile.arvan-worker`. The two-image CI scan does not cover it, and there is no Worker Trivy receipt in the evidence reviewed here. [Rollout build](../../infra/arvan-staging/ROLLOUT.md#1-review-and-stage-the-release) · [CI image scan](../../.github/workflows/phase3-isolated-evidence.yml) |

The P3-11 API/Web findings are superseded for the rebuilt images at the cited SHA. PR84 retains its role as a historical lab record, including its slim API, PostgreSQL, IdP and browser findings. The newer App-only results apply to the two images built by `staging-and-image-check`. This reconciliation did not run a fresh scan on `f67a051` or verify deployed image identities.

The evidence supports closing #83 if its scope is reconciling the old API/Web scans. The Issue's scope is not recorded in the local repository. If it includes the full stack, closure still requires scan receipts for the relevant image identities and owner disposition for any residual findings. Supervisor acceptance and release gates are separate.

## Implementation and isolated verification

Migration 017 adds owner-scoped folders with RLS and per-owner name uniqueness. A composite foreign key limits the optional conversation reference to the same owner. Deleting a folder clears that reference while preserving conversations and messages. The folder count includes active, unarchived conversations only.

The BFF signs folder reads and contextual writes, validates mutation CSRF and signs the exact cursor scope. The general active list and each folder paginate independently in the existing pinned and chronological order. Signed API coverage exercised two owners, duplicate names, create, rename, delete, move, archive counts and cursor scope. Browser fixtures covered the folder dialogs and preservation of chats on folder removal.

Local Web typecheck, lint, build and 159 Node tests passed with `TMPDIR=/tmp` for the Node fixture. Seventeen targeted Python tests and Python syntax checks passed.

## Arvan rollout

Migration 017 ran as `history_migrator` with bounded lock and statement timeouts before the application rollout. The rollout used `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh`. All 5 services were active. The 100 public requests across login and capabilities all returned HTTP 200. Checks confirmed schema 012–017, forced RLS, a validated composite foreign key and the 017 paging index. Direct logout GET returned 405. The credential source and systemd mount were 0600 and 0440. INT8, 100 fresh reranker pairs and Gemini-2.5-Flash-lite were verified. The deployment and temporary test account did not operate on `test1`.

The supervisor approved deployment with all 72 preflight rows preserved. A read-only before-and-after comparison verified exact equality of the 72 response-cache keys. An earlier timestamp heuristic matched 63 rows, and immediately before this deployment it matched 62. The expiry field is mutable, so the timestamp count cannot independently verify the identities of the historical 63 keys. The deployment retained all keys present at its start.

## Live browser and cleanup

A disposable account verified folder creation and rename, moving a saved chat into a folder, opening the same chat there and moving it out. The witness moved it back before deleting the folder and verified that the chat was restored to the general sidebar. The signed integration suite separately covered cross-owner denial and cursor scoping.

The browser verified Pin, Rename, Archive and restore. Four signed cursor sequences returned HTTP 200 on each page and exactly 24 unique conversations across pages of 20 and 4. The sidebar Load More displayed all 24. Soft Delete returned the composer focus, subsequent History detail returned 404, and PostgreSQL retained the deleted conversation and its message.

The account footer and menu, independent dialogs, three Settings tabs and standalone Support passed. The presidential query rendered in 0.87 s fresh and 0.83 s with history, with neutral wait copy and no remote routing, retrieval or generation stage recorded for either attempt. Direct logout GET returned 405. The protected POST returned 303 and the Keycloak login form returned 200.

The initial browser harness hit synthetic Enter and selector issues. A re-run used the actual Save button and stable conversation selectors. The final witness exited cleanly. The temporary account returned 204 on deletion and 404 on subsequent lookup. Scoped Product rows, SQLite answers, quota and attempts, and aliases were cleared. A read-only comparison confirmed exactly 72/72 pre-test response-cache keys remained. Supervisor acceptance is recorded separately.
