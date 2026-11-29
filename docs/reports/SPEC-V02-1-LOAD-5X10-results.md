# SPEC-V02-1-LOAD-5X10 — Arvan v0.2.1 results

The live tag was `v0.2.1-arvan-100users-qa`. Starting branch `phase3/completion`, SHA `f7b87f4644fe4d87a1b10684a7302bb64ed99b0d`. Local/release preflight matched. The test used five temporary Keycloak accounts through the ordinary HTTPS login flow. Each account reported quota 100. The five send loops started together and each submitted ten requests in sequence. Every send used a new conversation and unique correlators. Most financial questions used natural wording variants. The help prompts were shared, and two users received the same financial-literacy question. A send rejection was recorded immediately and the next different question was attempted. No send was retried. Polling used the original correlators with a 240-second client budget. Temporary Keycloak accounts were removed (5/5). Normal application records created by the test remain in the restricted datastores.

## Summary

HTTP admission and terminal response are separate. HTTP 202 is acceptance and HTTP 200 from live polling can carry a held or unknown outcome. Durations include polling cadence and are measured from the beginning of the POST.

- HTTP send counts: `{'202': 40, '503': 10}`. Last observed polling status counts: `{'200': 40, 'None': 10}`.
- Client outcomes: `{'ANSWER': 16, 'CONVERSATIONAL': 4, 'ENGINE_BUSY': 10, 'NO_ANSWER': 3, 'REVIEW_REQUIRED': 15, 'UNKNOWN': 2}`.
- Joined telemetry outcomes: `{'ANSWER': 16, 'CONTRACT_GATE_HELD': 15, 'CONVERSATIONAL': 4, 'LIVE_EXECUTION_ERROR': 2, 'NO_ANSWER': 3}`. PostgreSQL states: `{'attempt_pending': 23, 'attempt_unknown': 2, 'failed': 15}`. Persisted error codes: `{'LIVE_EXECUTION_ERROR': 2, 'LIVE_REVIEW_REQUIRED': 15}`.
- SQLite saved rows: **40**. Confirmed cache hits: **0**. Busy denials happen before an attempt ID exists.
- All requests, min / median / p95 / max seconds: **0.142 / 99.821 / 177.823 / 210.442**.
- Admitted requests, min / median / p95 / max seconds: **0.442 / 113.764 / 177.823 / 210.442**.

| Telemetry stage | Samples | Median ms |
| --- | ---: | ---: |
| queue_ms | 36 | 71236.0 |
| retrieval_ms | 36 | 29632.5 |
| generation_ms | 36 | 12564.0 |
| contract_gate_ms | 34 | 0.0 |
| save_ms | 23 | 18 |

Resources were sampled every two seconds. Worker CPU uses 100% per core. Host CPU uses percent of total host capacity. Host used memory is total minus available.
- Samples: 551; Worker peak **1670.75 MiB / 398.07% CPU**; host peak **3701.22 MiB / 100.0% CPU**.

## All 50 submissions

| User | Q | Send | Poll | Outcome | s | PG status | SQLite saved | Cache | Queue / retrieval / generation / gate / save (ms) |
| ---: | ---: | ---: | ---: | --- | ---: | --- | --- | --- | --- |
| 1 | 1 | 202 | 200 | ANSWER | 96.191 | attempt_pending | yes | — | 58566 / 29064 / 7464 / 0 / 16 |
| 1 | 2 | 202 | 200 | UNKNOWN | 210.442 | attempt_unknown | yes | — | 79114 / 28550 / 100226 / — / — |
| 1 | 3 | 202 | 200 | ANSWER | 37.503 | attempt_pending | yes | — | 6 / 29761 / 6426 / 0 / 18 |
| 1 | 4 | 202 | 200 | REVIEW_REQUIRED | 132.325 | failed | yes | — | 80853 / 30127 / 17556 / 0 / — |
| 1 | 5 | 202 | 200 | REVIEW_REQUIRED | 111.604 | failed | yes | — | 64908 / 28142 / 14659 / 0 / — |
| 1 | 6 | 202 | 200 | ANSWER | 111.624 | attempt_pending | yes | — | 70383 / 30655 / 9703 / 0 / 15 |
| 1 | 7 | 202 | 200 | REVIEW_REQUIRED | 136.444 | failed | yes | — | 79359 / 30055 / 25789 / 0 / — |
| 1 | 8 | 202 | 200 | REVIEW_REQUIRED | 124.001 | failed | yes | — | 62016 / 30171 / 27862 / 0 / — |
| 1 | 9 | 202 | 200 | CONVERSATIONAL | 0.515 | attempt_pending | yes | — | — / — / — / — / 18 |
| 1 | 10 | 202 | 200 | NO_ANSWER | 111.900 | attempt_pending | yes | — | 63226 / 30874 / 16043 / 0 / 18 |
| 2 | 1 | 202 | 200 | REVIEW_REQUIRED | 83.168 | failed | yes | — | 2 / 28790 / 50894 / 0 / — |
| 2 | 2 | 202 | 200 | ANSWER | 103.451 | attempt_pending | yes | — | 63271 / 28872 / 7992 / 0 / 14 |
| 2 | 3 | 202 | 200 | ANSWER | 152.686 | attempt_pending | yes | — | 116408 / 27710 / 7096 / 0 / 19 |
| 2 | 4 | 202 | 200 | ANSWER | 95.198 | attempt_pending | yes | — | 55981 / 29664 / 7036 / 0 / 18 |
| 2 | 5 | 202 | 200 | REVIEW_REQUIRED | 119.796 | failed | yes | — | 78650 / 28196 / 12288 / 0 / — |
| 2 | 6 | 202 | 200 | ANSWER | 119.884 | attempt_pending | yes | — | 73856 / 30263 / 14461 / 0 / 19 |
| 2 | 7 | 202 | 200 | REVIEW_REQUIRED | 152.840 | failed | yes | — | 74202 / 30636 / 45644 / 0 / — |
| 2 | 8 | 202 | 200 | REVIEW_REQUIRED | 111.609 | failed | yes | — | 42462 / 28649 / 39276 / 0 / — |
| 2 | 9 | 202 | 200 | CONVERSATIONAL | 0.508 | attempt_pending | yes | — | — / — / — / — / 20 |
| 2 | 10 | 202 | 200 | NO_ANSWER | 95.322 | attempt_pending | yes | — | 52521 / 32220 / 8318 / 0 / 17 |
| 3 | 1 | 503 | — | ENGINE_BUSY | 0.294 | — | no | — | — / — / — / — / — |
| 3 | 2 | 503 | — | ENGINE_BUSY | 0.239 | — | no | — | — / — / — / — / — |
| 3 | 3 | 503 | — | ENGINE_BUSY | 0.295 | — | no | — | — / — / — / — / — |
| 3 | 4 | 503 | — | ENGINE_BUSY | 0.193 | — | no | — | — / — / — / — / — |
| 3 | 5 | 503 | — | ENGINE_BUSY | 0.161 | — | no | — | — / — / — / — / — |
| 3 | 6 | 503 | — | ENGINE_BUSY | 0.146 | — | no | — | — / — / — / — / — |
| 3 | 7 | 503 | — | ENGINE_BUSY | 0.177 | — | no | — | — / — / — / — / — |
| 3 | 8 | 503 | — | ENGINE_BUSY | 0.166 | — | no | — | — / — / — / — / — |
| 3 | 9 | 503 | — | ENGINE_BUSY | 0.142 | — | no | — | — / — / — / — / — |
| 3 | 10 | 503 | — | ENGINE_BUSY | 0.155 | — | no | — | — / — / — / — / — |
| 4 | 1 | 202 | 200 | ANSWER | 75.117 | attempt_pending | yes | — | 28868 / 29683 / 15577 / 0 / 16 |
| 4 | 2 | 202 | 200 | ANSWER | 79.131 | attempt_pending | yes | — | 42006 / 29259 / 6639 / 0 / 17 |
| 4 | 3 | 202 | 200 | REVIEW_REQUIRED | 177.823 | failed | yes | — | 121504 / 28450 / 26348 / 0 / — |
| 4 | 4 | 202 | 200 | ANSWER | 41.668 | attempt_pending | yes | — | 4355 / 29601 / 6689 / 0 / 17 |
| 4 | 5 | 202 | 200 | ANSWER | 124.419 | attempt_pending | yes | — | 81415 / 28540 / 10197 / 0 / 17 |
| 4 | 6 | 202 | 200 | REVIEW_REQUIRED | 140.535 | failed | yes | — | 71395 / 29791 / 36092 / 0 / — |
| 4 | 7 | 202 | 200 | ANSWER | 95.263 | attempt_pending | yes | — | 50402 / 29798 / 12066 / 0 / 18 |
| 4 | 8 | 202 | 200 | REVIEW_REQUIRED | 115.746 | failed | yes | — | 75180 / 30206 / 10011 / 0 / — |
| 4 | 9 | 202 | 200 | CONVERSATIONAL | 0.442 | attempt_pending | yes | — | — / — / — / — / 20 |
| 4 | 10 | 202 | 200 | NO_ANSWER | 123.969 | attempt_pending | yes | — | 78247 / 33151 / 10484 / 0 / 15 |
| 5 | 1 | 202 | 200 | ANSWER | 129.406 | attempt_pending | yes | — | 87602 / 29213 / 9854 / 0 / 22 |
| 5 | 2 | 202 | 200 | UNKNOWN | 206.722 | attempt_unknown | yes | — | 74491 / 29466 / 100456 / — / — |
| 5 | 3 | 202 | 200 | ANSWER | 70.521 | attempt_pending | yes | — | 29934 / 29193 / 7880 / 0 / 16 |
| 5 | 4 | 202 | 200 | REVIEW_REQUIRED | 120.275 | failed | yes | — | 77086 / 29381 / 13209 / 0 / — |
| 5 | 5 | 202 | 200 | REVIEW_REQUIRED | 115.629 | failed | yes | — | 72449 / 28747 / 12840 / 0 / — |
| 5 | 6 | 202 | 200 | ANSWER | 119.929 | attempt_pending | yes | — | 76429 / 29390 / 10125 / 0 / 17 |
| 5 | 7 | 202 | 200 | REVIEW_REQUIRED | 128.026 | failed | yes | — | 76919 / 30068 / 20768 / 0 / — |
| 5 | 8 | 202 | 200 | ANSWER | 115.927 | attempt_pending | yes | — | 71077 / 29829 / 11152 / 0 / 18 |
| 5 | 9 | 202 | 200 | CONVERSATIONAL | 0.514 | attempt_pending | yes | — | — / — / — / — / 18 |
| 5 | 10 | 202 | 200 | REVIEW_REQUIRED | 95.124 | failed | yes | — | 47865 / 30303 / 16443 / 0 / — |

## Bottleneck and next step

- All 40 admitted requests returned HTTP 202 then a terminal HTTP 200 poll. Of 50 sends, 23 (46%) reached READY: 16 grounded-format answers, four local conversational replies and three explicit NO_ANSWER outcomes. Fifteen passed transport but were held by the result contract. Two ended UNKNOWN with LIVE_EXECUTION_ERROR and had approximately 100 seconds in generation each. The harness recorded zero HTTP/client timeouts and no HTTP 5xx other than the ten admission 503 responses. The two application errors lack a more specific cause in stored evidence.
- The ten admission rejections came from one session. Its first request arrived while the four slots were occupied, and it then submitted the other distinct questions immediately without waiting on any admitted result. The SQLite window count also showed ten ENGINE_BUSY admission rows. This workload exposes first-burst rejection and uneven admission. It does not estimate a uniformly paced multi-user 503 rate.
- The queue median of 71.236 s dominates retrieval (29.633 s) and generation (12.564 s). The single retrieval lane serialized work while the Worker nearly used its four-core allowance and host CPU reached 100%. The sampled Worker memory stayed below 1.64 GiB against a 6 GiB limit. The median projection of 0 ms is rounded and measures only the final staging projection; producer-side validation is included in generation. The 15 holds remain significant despite negligible local projection time.
- The journal scan from 02:44:33 through 03:03:20 UTC found no matching upstream timeout, startup denial, Worker failure or telemetry write-error markers. Worker, API, Bootstrap, Web and Nginx were active after the run. No deployment, restart or config change was performed.
- **First change before 10/20 users:** improve admission fairness and cap queue wait with explicit backpressure before a request consumes a processing slot. Measure the retrieval service under CPU capacity appropriate to more parallel work before raising the slot count. Re-run the same five-user workload with explicit pacing and compare 503 and queue p95. Keep the contract holds visible and instrument bounded producer failure/hold subcategories before attempting to change the result gate.
