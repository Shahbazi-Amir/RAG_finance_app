# SPEC-V02-DEBUG-MTLS — Private listener startup ordering

Branch `phase3/completion`, baseline `2736fabe8334f37983876458545184abd1796b8a`. Reviewed the scoped `4edadd3..2736fab` diff and filtered read-only Arvan journal entries from 17:07 to 17:15 UTC on 2026-11-28.

## Observation and cause

At 17:07:17 systemd marked the Product API started. It logged `PRIVATE_STAGING_STARTUP_DENIED` and exited `78/CONFIG` three times starting at 17:07:19. Bootstrap was listening on 18444 at 17:07:19. Product API first listened on 18443 at 17:07:53. The repeat sequence during rollback reached 18443 at 17:09:23. The log emits a generic pre-listen denial, so it does not identify an individual rejected call.

The startup ordering defect is in the overlap between `deploy-arvan.sh`'s restart loop and the worker's `Type=simple` start. The pinned worker initializes retrieval before serving its private socket (`infra/nb23-v4/worker.py:49–57`). The Product API's live dispatch requires the protected socket and a ready probe during app construction (`src/phase3/rag_runtime/arvan_live_dispatch.py:124–161`) before binding 18443. Its startup handler reports configuration denial and exits 78 (`apps/api/private_staging_asgi.py:391–395`). systemd treated the worker process launch as readiness. The restart loop started the API and reached the mTLS gate while the API still had no listener. The same sequence on rollback supports a preexisting race exposed by cold startup. The scoped diff changed public smoke checks and retrieval policy/result validation, while the private TLS settings and smoke assertions were identical.

## Change and verification

The worker unit now uses bounded `ExecStartPost` readiness as the API account. It verifies the restricted Unix socket and its exact ready response so the subsequent API start waits for the actual worker. The deploy script waits for both private loopback listeners before running the unchanged #143 tests. Transport readiness and the certificate assertions remain separate, and a late or absent listener fails deployment.

`python3 -B -m unittest discover -s tests/phase3/foundation -p 'test_arvan_private_readiness.py' -v` passed four tests with local Unix socket permission. The default workstation sandbox denied the initial bind. Tests cover a delayed real Unix worker, timeout, unsafe file rejection and ordering before the original smoke. `bash -n infra/arvan-staging/deploy-arvan.sh`, local `--dry-run` and `git diff --check` passed. The Arvan session was read-only. Live retest remains part of a separately authorized deployment attempt.
