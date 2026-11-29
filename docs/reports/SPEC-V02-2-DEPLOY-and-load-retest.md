# SPEC-V02-2 — v0.2.2 Arvan rollout and 5×10 retest

Runtime SHA `5f1e4dd60eff05298bf481ba2468651f3a6c2ba0` on `phase3/completion`. [Exact-SHA CI 46219751920](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46219751920) passed 7/7 with zero CRITICAL and HIGH findings on API and Web.

## Backup and live gate

Verified the existing app and Keycloak dump checksums. Created `/root/rag-arvan-backups/pre-v022-5f1e4dd` after checking the running rollback files against v0.2.1. It holds the previous Worker image identity, changed runtime files, systemd units, Nginx vhosts and a fresh PostgreSQL custom archive (728,962 bytes). The fresh archive passed `pg_restore -l` and its SHA-256 was `4a85c3b79582ec4af25ba5091152b4ea563fd300947042e8a45c6e966c635238`. Rollback was armed for a deployment or critical live gate failure.

At 03:27:16 UTC on 2026-11-29, `deploy-arvan.sh` passed its live gate. Worker, API, Bootstrap OIDC, Web and Nginx were all active. The service journal scan reported zero `78/CONFIG` exits. Public login and capabilities returned 100/100 HTTP 200. The paired mTLS checks passed on 18443 and 18444, covering rejection without a client certificate and success with an approved certificate. RS256 and PKCE S256 passed via discovery and the realm/client check. Protected paths, other realms and legacy IdP paths returned 404. GET logout returned 405. The API quota configuration remained 100 and all five browser-authenticated sessions reported 100. The running Worker used the image built offline with `NB23_SPEC03E=1`.

## Workload and comparison

Same 50 inputs as [v0.2.1](SPEC-V02-1-LOAD-5X10-results.md). Five independent Keycloak accounts used the ordinary HTTPS login and ran ten sequential sends each in parallel. Each 503 remained in the primary denominator and the client honored the delay before the next distinct send. The temporary users were cleaned up 5/5. Telemetry and PostgreSQL were joined read-only by attempt. Durations include polling cadence, and unique send IDs were used. Multiple runtime changes and the retry delay were applied together, so this is a release comparison.

| Metric | v0.2.1 | v0.2.2 |
| --- | ---: | ---: |
| Terminal READY (ANSWER + NO_ANSWER + help) | 23/50 (46%) | 14/50 (28%) |
| ANSWER / NO_ANSWER / help | 16 / 3 / 4 | 6 / 4 / 4 |
| ENGINE_BUSY (HTTP 503) | 10 | 21 |
| CONTRACT_GATE_HELD | 15, no reason detail | 5 {'PRODUCER_EVIDENCE_OR_FORMAT': 3, 'REASONING_MISSING_OR_NONZERO': 2} |
| LIVE_EXECUTION_ERROR / LIVE_PROVIDER_ERROR / LIVE_TIMEOUT / LIVE_QUEUE_TIMEOUT | 2 / — / — / — | 1 / 0 / 0 / 9 |
| All requests, median / p95 / maximum (s) | 99.821 / 177.823 / 210.442 | 16.965 / 70.763 / 161.629 |
| Admitted requests, median / p95 / maximum (s) | 113.764 / 177.823 / 210.442 | 41.591 / 78.853 / 161.629 |
| queue_ms median (ms) | 71236.0 | 25231 (n=25) |
| retrieval_ms median (ms) | 29632.5 | 31729 (n=16) |
| generation_ms median (ms) | 12564.0 | 8752.5 (n=16) |
| contract_gate_ms median (ms) | 0.0 | 0 (n=15) |
| save_ms median (ms) | 18 | 17 (n=14) |
| Worker peak RAM (MiB) | 1670.75 | 1674.98 |
| Worker peak CPU (% of one core) | 398.07 | 397.56 |
| Host peak RAM (MiB) | 3701.22 | 3718.33 |
| Host peak CPU (% of total capacity) | 100.00 | 100.00 |

- Send HTTP: `{202: 29, 503: 21}`. Last polling HTTP: `{200: 29, None: 21}`. Terminal client outcomes: `{'ANSWER': 6, 'CONVERSATIONAL': 4, 'ENGINE_BUSY': 21, 'NO_ANSWER': 4, 'REVIEW_REQUIRED': 5, 'UNKNOWN': 10}`.
- SQLite telemetry outcomes: `{'ANSWER': 6, 'CONTRACT_GATE_HELD': 5, 'CONVERSATIONAL': 4, 'LIVE_EXECUTION_ERROR': 1, 'LIVE_QUEUE_TIMEOUT': 9, 'NO_ANSWER': 4}`. PostgreSQL states: `{'attempt_pending': 14, 'attempt_unknown': 10, 'failed': 5}`. PostgreSQL error codes: `{'LIVE_EXECUTION_ERROR': 1, 'LIVE_QUEUE_TIMEOUT': 9, 'LIVE_REVIEW_REQUIRED': 5}`.
- Retry-After values on ENGINE_BUSY: `{5: 21}`. Saved results: 29. Confirmed cache hits: 0. Resource samples: 275.

## All 50 requests

| User | Question | Send HTTP | Poll HTTP | Outcome | Seconds | Telemetry outcome / review category | Stage ms (queue / retrieval / generation / contract / save) |
| ---: | ---: | ---: | ---: | --- | ---: | --- | --- |
| 1 | 1 | 202 | 200 | UNKNOWN | 34.454 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 1 | 2 | 202 | 200 | UNKNOWN | 161.629 | LIVE_EXECUTION_ERROR / — | 28866 / 32162 / 100156 / — / — |
| 1 | 3 | 202 | 200 | UNKNOWN | 33.430 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 1 | 4 | 202 | 200 | ANSWER | 37.615 | ANSWER / — | 1 / 30937 / 3805 / 0 / 19 |
| 1 | 5 | 202 | 200 | REVIEW_REQUIRED | 78.853 | CONTRACT_GATE_HELD / REASONING_MISSING_OR_NONZERO | 25231 / 29392 / 22975 / 0 / — |
| 1 | 6 | 202 | 200 | ANSWER | 49.990 | ANSWER / — | 6177 / 32011 / 9672 / 0 / 33 |
| 1 | 7 | 202 | 200 | REVIEW_REQUIRED | 62.335 | CONTRACT_GATE_HELD / PRODUCER_EVIDENCE_OR_FORMAT | 20340 / 30833 / 10721 / 0 / — |
| 1 | 8 | 202 | 200 | REVIEW_REQUIRED | 49.832 | CONTRACT_GATE_HELD / PRODUCER_EVIDENCE_OR_FORMAT | 0 / 31266 / 14299 / 0 / — |
| 1 | 9 | 202 | 200 | CONVERSATIONAL | 0.393 | CONVERSATIONAL / — | — / — / — / — / 15 |
| 1 | 10 | 202 | 200 | NO_ANSWER | 41.591 | NO_ANSWER / — | 1 / 31566 / 8542 / 0 / 18 |
| 2 | 1 | 503 | — | ENGINE_BUSY | 0.531 | — / — | — |
| 2 | 2 | 503 | — | ENGINE_BUSY | 0.149 | — / — | — |
| 2 | 3 | 503 | — | ENGINE_BUSY | 0.160 | — / — | — |
| 2 | 4 | 503 | — | ENGINE_BUSY | 0.160 | — / — | — |
| 2 | 5 | 503 | — | ENGINE_BUSY | 0.150 | — / — | — |
| 2 | 6 | 503 | — | ENGINE_BUSY | 0.144 | — / — | — |
| 2 | 7 | 202 | 200 | ANSWER | 41.767 | ANSWER / — | 7 / 32099 / 8963 / 0 / 23 |
| 2 | 8 | 202 | 200 | UNKNOWN | 33.491 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 2 | 9 | 503 | — | ENGINE_BUSY | 0.150 | — / — | — |
| 2 | 10 | 503 | — | ENGINE_BUSY | 0.142 | — / — | — |
| 3 | 1 | 202 | 200 | UNKNOWN | 34.563 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 3 | 2 | 202 | 200 | UNKNOWN | 33.686 | LIVE_QUEUE_TIMEOUT / — | 30008 / — / — / — / — |
| 3 | 3 | 503 | — | ENGINE_BUSY | 0.142 | — / — | — |
| 3 | 4 | 503 | — | ENGINE_BUSY | 0.195 | — / — | — |
| 3 | 5 | 503 | — | ENGINE_BUSY | 0.160 | — / — | — |
| 3 | 6 | 503 | — | ENGINE_BUSY | 0.140 | — / — | — |
| 3 | 7 | 503 | — | ENGINE_BUSY | 0.142 | — / — | — |
| 3 | 8 | 503 | — | ENGINE_BUSY | 0.173 | — / — | — |
| 3 | 9 | 202 | 200 | CONVERSATIONAL | 0.459 | CONVERSATIONAL / — | — / — / — / — / 18 |
| 3 | 10 | 202 | 200 | NO_ANSWER | 70.763 | NO_ANSWER / — | 27626 / 34020 / 5087 / 0 / 17 |
| 4 | 1 | 202 | 200 | UNKNOWN | 34.641 | LIVE_QUEUE_TIMEOUT / — | 30003 / — / — / — / — |
| 4 | 2 | 503 | — | ENGINE_BUSY | 0.193 | — / — | — |
| 4 | 3 | 503 | — | ENGINE_BUSY | 0.190 | — / — | — |
| 4 | 4 | 503 | — | ENGINE_BUSY | 0.149 | — / — | — |
| 4 | 5 | 503 | — | ENGINE_BUSY | 0.146 | — / — | — |
| 4 | 6 | 503 | — | ENGINE_BUSY | 0.155 | — / — | — |
| 4 | 7 | 503 | — | ENGINE_BUSY | 0.166 | — / — | — |
| 4 | 8 | 202 | 200 | ANSWER | 70.531 | ANSWER / — | 29982 / 31616 / 7745 / 0 / 16 |
| 4 | 9 | 202 | 200 | CONVERSATIONAL | 0.471 | CONVERSATIONAL / — | — / — / — / — / 16 |
| 4 | 10 | 202 | 200 | NO_ANSWER | 66.772 | NO_ANSWER / — | 24674 / 35836 / 2661 / 0 / 16 |
| 5 | 1 | 202 | 200 | REVIEW_REQUIRED | 67.521 | CONTRACT_GATE_HELD / REASONING_MISSING_OR_NONZERO | 2 / 30772 / 34647 / 0 / — |
| 5 | 2 | 202 | 200 | UNKNOWN | 33.400 | LIVE_QUEUE_TIMEOUT / — | 30002 / — / — / — / — |
| 5 | 3 | 503 | — | ENGINE_BUSY | 0.145 | — / — | — |
| 5 | 4 | 202 | 200 | UNKNOWN | 33.471 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 5 | 5 | 202 | 200 | UNKNOWN | 33.538 | LIVE_QUEUE_TIMEOUT / — | 30001 / — / — / — / — |
| 5 | 6 | 202 | 200 | ANSWER | 62.404 | ANSWER / — | 24186 / 31885 / 3622 / 0 / 17 |
| 5 | 7 | 202 | 200 | ANSWER | 62.435 | ANSWER / — | 24951 / 31842 / 3870 / 0 / 18 |
| 5 | 8 | 202 | 200 | REVIEW_REQUIRED | 70.520 | CONTRACT_GATE_HELD / PRODUCER_EVIDENCE_OR_FORMAT | 23899 / 30309 / 15683 / 0 / — |
| 5 | 9 | 202 | 200 | CONVERSATIONAL | 0.505 | CONVERSATIONAL / — | — / — / — / — / 17 |
| 5 | 10 | 202 | 200 | NO_ANSWER | 54.087 | NO_ANSWER / — | 15276 / 32047 / 5316 / 0 / 15 |

## Release decision

The operational and security gate passed. All five services remained active after load, the official mTLS smoke passed again and Docker reported no Worker OOM. The v0.2.2 tag records this measured pilot deployment. **Stable release and larger load steps: NO-GO. Production: NO-GO. Phase 4: LOCKED.**

The READY rate fell from 46% to 28% and ENGINE_BUSY rose from 20% to 42%. Busy responses were distributed across four accounts (by test-account ordinal: 0, 8, 6, 6, 1), compared with one account in v0.2.1. All 21 included Retry-After 5. Nine accepted requests expired before retrieval started, with 30,001–30,008 ms in the queue. Single-worker retrieval took a median 31,729 ms and saturated the four-core Worker and host. Worker RAM increased 4.23 MiB in the sampled peak. The lower all-request median includes more fast rejections. The lower count of contract holds coincided with fewer attempts reaching the contract gate (15 timed checks versus 34). Five holds remain: three evidence/format and two reasoning checks.

One generic execution failure occurred after 100,156 ms in generation. Zero had a classified provider transport error or provider timeout. The remaining generic code does not identify the exception. Fourteen SQLite READY results still have PostgreSQL attempt_pending, consistent with the existing staging result path. Before repeating at 5 users or scaling to 10/20, resolve admission and queue expiry against measured serial retrieval latency and add a bounded diagnostic for the unidentified generation exception.
