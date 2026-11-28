# SPEC-V02-02C — Unanswered replay and concurrency evidence

Baseline `e3cb9ea7d6d885ea0df24b764af98a52c629dabf` on `phase3/completion`. [Previous attempt and quota audit](SPEC-V02-02B-attempt-pending-fix-and-quota-check.md)

## Read-only extraction

PostgreSQL SELECTs used `default_transaction_read_only=on`. SQLite used URI `mode=ro` and `PRAGMA query_only=ON`. The comparison matched (owner, conversation, user message, attempt) and verified **46 PostgreSQL attempts, 29 saved results and 17 unmatched questions**. The extraction read exact text in process memory for identification and length. This report uses chronological aliases and excludes raw text and internal IDs. Account labels were resolved from read-only identity data.

| Alias | Account | Created UTC | Characters |
| --- | --- | --- | ---: |
| Q01 | Other account | 2026-11-26 18:18:04 | 60 |
| Q02 | Other account | 2026-11-26 18:31:43 | 15 |
| Q03 | Other account | 2026-11-26 18:34:33 | 15 |
| Q04 | Other account | 2026-11-26 18:36:10 | 24 |
| Q05 | test1 | 2026-11-28 10:09:19 | 30 |
| Q06 | test1 | 2026-11-28 10:12:39 | 61 |
| Q07 | test1 | 2026-11-28 10:13:27 | 69 |
| Q08 | test1 | 2026-11-28 10:14:31 | 106 |
| Q09 | test1 | 2026-11-28 10:15:19 | 79 |
| Q10 | test1 | 2026-11-28 10:16:22 | 126 |
| Q11 | test1 | 2026-11-28 10:17:25 | 132 |
| Q12 | test2 | 2026-11-28 10:21:56 | 111 |
| Q13 | test2 | 2026-11-28 10:32:14 | 36 |
| Q14 | test2 | 2026-11-28 10:34:26 | 36 |
| Q15 | test2 | 2026-11-28 10:35:28 | 15 |
| Q16 | test2 | 2026-11-28 10:37:04 | 36 |
| Q17 | test2 | 2026-11-28 12:49:21 | 23 |

## Replay and load status

The available staging test credential was inspected in place for account allowlist membership. It belongs outside test1–test5. No credential source for those accounts was found in the inspected staging configuration and backup directories. The anonymous History GET returned HTTP 401. No alternate identity or session was used. No replay POST requests were sent.

| Users | Successful / sent | Errors or timeouts | Min / median / max | Peak Worker / host RAM and CPU |
| ---: | --- | --- | --- | --- |
| 1 | 0 sent, five samples pending | Unmeasured | Unmeasured | Unmeasured |
| 2 | 0 sent | Unmeasured | Unmeasured | Unmeasured |
| 3 | 0 sent | Unmeasured | Unmeasured | Unmeasured |
| 5 | 0 sent | Unmeasured | Unmeasured | Unmeasured |

An idle-time sample at 20:14:13 UTC showed the Worker container at 0.04% CPU and 1.607 GiB of its 6 GiB cap, with 8437 MiB host RAM available. Nginx, API and Worker were active. These are baseline readings. Filtered journals covering 2026-11-26 18:00 UTC through 2026-11-28 13:00 UTC contained nine API startup-denial and four Worker permission-error markers. The journal scan found no matching Nginx upstream-timeout or SQLite exception markers. The scan excluded sensitive lines, and these aggregate events lack an attempt-level join.

## Interpretation and SPEC-V02-02D

The deployed flow recorded claims before dispatch and kept failures in volatile state. The persisted evidence therefore cannot distinguish queue, retrieval, provider or result-store failures for these 17 questions. Source shows a four-slot admission limit, one retrieval executor, two generation workers and a 120-second private Worker read timeout. A fifth request arriving while all four slots remain held is designed to receive `503 ENGINE_BUSY`. This is a source-derived expectation. No live saturation, cache-miss latency, timeout rate or resource peak was measured.

**Priority 1 for SPEC-V02-02D** — Add an owner/attempt-correlated, durable operational outcome and stage timestamps for admission, retrieval queue/start/end, generation and result save. Keep these telemetry records free of question, answer and credential text. Repeat the serial and stepped cache-miss comparison using securely provisioned test1–test5 sessions, including stage timings and existing cache-hit metadata. Use the resulting evidence to decide which stage to change.
