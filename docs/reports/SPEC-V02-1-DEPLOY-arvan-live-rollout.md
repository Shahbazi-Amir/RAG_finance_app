# SPEC-V02-1-DEPLOY — Arvan v0.2.1 pilot rollout

Started at 02:34:46 UTC on 2026-11-29. Deployed runtime SHA `8c32e18b56baf1d285bf5ce29197a94114b612c4` from `phase3/completion`. The annotated release tag `v0.2.1-arvan-100users-qa` includes this report as a docs-only commit above the tested runtime. [Exact-runtime CI](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46186043590) had seven successful jobs and 0 CRITICAL / 0 HIGH for API and Web.

## Backup and rollback

The fresh protected backup at `/root/rag-arvan-backups/pre-v021-8c32e18` contains the application and Keycloak dumps (638493 and 259711 bytes), verified with archive listing and SHA-256. Six changed files matched the previous release before being backed up; one new path was recorded. The prior configuration, units, vhosts and Worker image identity were preserved for rollback. The Worker image remained the verified v0.2 image. Previous freeze tags were preserved.

## Live verification

| Check | Result |
| --- | --- |
| Services | Worker, Product API, Bootstrap OIDC, Web and Nginx all active. API and Bootstrap had zero 78/CONFIG exits during rollout. |
| Public availability | 100/100 HTTP 200 across login and product capabilities, 0/100 HTTP 5xx. |
| mTLS #143 | Official paired checks passed on 18443 and 18444, including rejection without a client certificate and a valid response with an approved certificate. |
| RS256 / PKCE S256 | Same-domain discovery policy and live realm/client check passed. |
| HTTP ingress #143 | The deployment gate verified 404 on the protected public paths, other realms, the old IdP host and its blocked paths. GET logout returned 405. |
| Quota | The server setting was changed atomically from 20 to 100 and read back as 100 under the API account. Existing per-account overrides were preserved. |
| Telemetry | The running API initialized the private telemetry database with the required columns. At read-only check time it contained zero rows. A scratch database under the API user exercised the deployed writer through write/reopen, including all durations. A separate scratch dispatch of the Persian help prompt produced a conversational result and persisted its terminal telemetry and save duration with no provider call. |

No authenticated owner or user replay was part of this operational gate. The next verification wave can confirm live telemetry rows and UI behavior through owner testing, followed by separately controlled 5, 10 and 20-user steps. These results apply to the staging pilot. **Production: NO-GO. Phase 4: LOCKED.**
