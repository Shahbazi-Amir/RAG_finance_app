# Phase 3 engine and infrastructure snapshot

Read-only live inventory collected on 2026-12-08 from `root@95.38.235.93` (`ragfinance.ir`). This is a freeze checkpoint for the running Phase 3 release. It does not confer any separate Module 00/01 gate or capacity certification.

## Release identity

| Item | Verified value |
|---|---|
| Deployed application revision | `4bfe7601eb7018c344681ad8c69282f6f21c6c2e` |
| Branch | `phase3/completion` |
| Prompt | `prompt-v20`, pinned at `3be19044325fdd694bfbe610e18860550e4ca20d` |
| Response-cache version | `grounded-cache-v29` |
| SHA-256 of deployed `src/phase3/rag_runtime/answer_presentation.py` | `4287bcc48880b99dfe442af1afa5eacff4f6a840e5106a0c76feb15eda0e5baa` |
| API / Web working directories | `/opt/rag-finance-staging/phase3/arvan-candidate` and its `apps/web` subdirectory |

The running release is a Git export. The deployed SHA is from the verified application rollout and its retained release package under `/root/rag-arvan-backups/release-4bfe760.DkeLwa`. All 11 application paths changed since the prompt pin passed a live SHA-256 comparison against the repository. This includes the prompt file. The whole file includes runtime presentation code, so its digest identifies the deployed file rather than the prompt string alone. The closure tag points to the documentation commit that records this application revision.

## Host and process inventory

| Item | Observation |
|---|---|
| Host | Ubuntu 24.04.4 LTS, 4 vCPU, Intel Xeon E3-12xx v2 (Ivy Bridge, IBRS) |
| CPU | AVX exposed. AVX2 and VNNI were absent from the exposed flags. Load averages at sampling were 1.38 / 0.35 / 0.31. |
| RAM | 11 GiB reported by `free -h`, 3.6 GiB used, 8.1 GiB available, no swap |
| Disk before backup | `/dev/vda3`, 70 GiB total, 16 GiB used, 52 GiB available, 23% used |
| Runtime | API Python 3.13.15, Web Node v22.16.0, PostgreSQL 17 |
| Service memory snapshot | API about 62 MiB, Web about 68 MiB, from systemd `MemoryCurrent` |
| Active systemd units | `rag-arvan-api`, `rag-arvan-web`, `rag-arvan-worker`, `rag-arvan-bootstrap-oidc`, `nginx`, `postgresql@17-db55_clone`. The `postgresql` wrapper was active/exited. |

Docker containers observed with `docker ps -a`:

| Container | Active image / ID | Observed CPU and memory |
|---|---|---|
| `rag-arvan-retrieval` | `rag-nb23-worker:arvan-cp45`, `2cae4ea904e3` | 0.04%, 1.626 GiB / 6 GiB |
| `rag-arvan-idp-keycloak-1` | `mirror-docker.runflare.com/keycloak/keycloak` by digest, `7e66a96e4739` | 0.53%, 684.2 MiB / 1.5 GiB |
| `rag-arvan-idp-db-1` | `docker.arvancloud.ir/library/postgres` by digest, `73bedc9eaa01` | 0.05%, 52.07 MiB / 512 MiB |

Docker reported one named volume, `rag-arvan-idp_keycloak-db`, used by the Keycloak PostgreSQL container. Retrieval uses bind mounts for the source corpus, model cache, NB22E bundle, runtime dependencies, and worker IPC. The Keycloak theme is a host bind mount. The remaining short image IDs were `a08bedddca8c` (worker pre-v022 and v02-df26318), `1cfaf259e524` (v02-53f9cc8), `249da80ab513` (v02-2736fabe), `8d9458a3da54` (arvan-pane-7f0c54d3ba4b and v01-pre-v02), `9d252a748ecb` (arvan-turn-c87b21189950), `c3a97a4ee561` (arvan-cp45-before-candidate), and `562111b88caa` (both `ubuntu:24.04` tags). The active worker image also has rollback aliases. The complete image/tag/ID list and container, volume, and network inspection records are retained in the restricted backup. CPU and memory figures are point-in-time observations.

## Retrieval, model and data inventory

- **Dense retrieval:** Embedded Qdrant local storage, collection `rag_finance_phase2_dense_v1`, **3,488 vectors**, 384 dimensions, cosine distance. The worker opens a private copy of the immutable source index. There is no separate Qdrant container in the running inventory.
- **Sparse and reranking:** The pinned NB23 CPU worker combines Qdrant dense candidates with the local `sparse_index_v1` artifacts and reranks the candidates using ONNX Runtime. The model assets are `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, and `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` at revision `1427fd652930e4ba29e8149678df786c240d8825` with `model_quint8_avx2.onnx`. The asset name is independent of the host CPU flags.
- **Generation:** API-based `Gemini-2.5-Flash-lite`, configured gateway base `https://ai-diag.ragfinance.ir/v1`, operation `chat/completions`. The dispatcher performs local routing, checks sources and the response contract, and permits one bounded repair. Endpoint credentials are held by systemd and were not emitted.
- **History and identity:** The application uses PostgreSQL `db55_empty_clone` on port 55437. The cluster also lists `postgres`, `template0`, and `template1`. The Keycloak container cluster lists `keycloak`, `postgres`, and PostgreSQL templates. Live staged answers and the response cache are in SQLite under `/var/lib/rag-arvan-api`.

| Store | Entity | Rows at capture |
|---|---|---:|
| Product PostgreSQL | `history_l1.conversations` | 218 |
| Product PostgreSQL | `history_l1.messages` | 468 |
| Product PostgreSQL | `history_l1.folders` | 2 |
| Product PostgreSQL | `history_l1.answers` | 0 |
| Product PostgreSQL | `history_l1.execution_attempts` | 496 |
| API SQLite | `answers.sqlite3/answers` | 442 |
| API SQLite | `response-cache.sqlite3/response_cache` | 177 |
| API SQLite | `attempt-telemetry.sqlite3/telemetry` | 540 |
| API SQLite | `daily-quota.sqlite3/admissions` | 506 |

Counts include all rows present in the named tables. The response-cache count includes stored namespaces and is not an active-key hit rate. Evidence came from read-only PostgreSQL counts, SQLite table counts, Qdrant collection metadata, systemd properties, Docker inspection, and the on-disk model assets.

## Commits through the live checkpoint

| Commit | Change |
|---|---|
| `3be19044325fdd694bfbe610e18860550e4ca20d` | Pin the independent decision summary in `prompt-v20`. |
| `8e844656fdc4ad8239b6d477ed53143b80f8509e` | Register `prompt-v20` in prompt version history. |
| `209d5056fa73bdbe16ea866bbe0aee1016919354` | Preserve chat navigation and improve folder and message actions. |
| `a55b58f3b92560a5d57522fdd7ea6977f58d6a75` | Scope sends and cancellation by chat, and distinguish error outcomes. |
| `7d08bfe3891e6c89bf0955edd20b64d04235713f` | Preserve independently cited prose around formula cards. |
| `ae10c4129a6b909b6c5dff6734e10a388e04e2f5` | Sign folder creation and fix large history reads and sidebar hydration. |
| `b4e4b627e2badfcd00dac38dd2fcb48f8b76e066` | Stream paginated history and polish folder and message controls. |
| `4bfe7601eb7018c344681ad8c69282f6f21c6c2e` | Complete the six error outcomes, add diagnostics, recover grounded replies, and refine local routing. |

## Recovery copy

The server backup is `/root/backups/ragfinance-phase3-freeze-20261208-1030/` with directory mode `0700`. It includes host PostgreSQL and Keycloak SQL dumps and role definitions, a consistent physical Keycloak PostgreSQL volume backup, the Qdrant source, model and retrieval runtime files, Docker image and configuration metadata, the API/Web release, host and reverse-proxy configuration, and online SQLite backups. The restricted copy contains `RESTORE.md`, `SHA256SUMS.txt`, and `VERIFICATION.txt`. Environment files, private keys, and user data remain on the server in the restricted backup.

At 2026-12-08 07:07:55 UTC, verification passed for the SQL dump trailers, gzip and tar readability, Qdrant source checksums and SQLite integrity, and the full SHA-256 manifest. The archived Qdrant database contained 3,488 points. The backup occupies 2,397,229,951 bytes (2.3 GiB). The SHA-256 of `SHA256SUMS.txt` is `5c934608f139f30e9167a74d99b4f99e5720e7e2635064083d48fa22a3bf91cc`. API and Web were active after backup. A restore drill is pending.
