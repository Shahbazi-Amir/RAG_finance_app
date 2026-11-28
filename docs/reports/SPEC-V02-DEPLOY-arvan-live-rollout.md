# SPEC-V02-DEPLOY — Arvan v0.2 live verification

On 2026-11-28 the third attempt deployed runtime source `df26318c4a7dc7e0f73bcea60b89587703a007a4` from `phase3/completion`. The freeze tag `v0.2-arvan-100users-fast` includes this evidence as a docs-only commit above the tested runtime source. The frozen rollback tag stays at `4edadd3e784e1f9500dd9da8d4b6f6e40833cd13`.

## Backup and rollout

- Verified all five SHA-256 entries for the pre-deploy backup at `/root/rag-arvan-backups/pre-v02-20261128T170318Z`. The existing application, Keycloak and maintenance database dumps are 638493, 259712 and 2086 bytes respectively. The prior isolated application restore took one second and verified migration 011 and forced RLS.
- At 18:32:21 UTC, staged bytes matched the Git export before invoking `deploy-arvan.sh`. The offline Worker image `sha256:a08bedddca8c1539f869fadc4b808a157a068669775b20009774f8d56e971bcc` embeds the updated Worker and snapshot overlay. Its revision label matched the deployed SHA. Before activation, seven changed files were backed up and two new paths were recorded for rollback.
- The Worker directory and socket were both observed as mode 0700, owned by `rag-arvan-api:rag-arvan-api`. The daemon responded to the private ready probe, the Product API reached its listener with zero `78/CONFIG` exits, and the effective deployment smoke gate passed.

## Live gate

| Check | Observed result |
| --- | --- |
| Services | Worker, API, Bootstrap OIDC, Web and Nginx were all active after deploy and after the benchmark. Each showed zero automatic restarts at the final check. |
| HTTP health | 100/100 HTTP 200, split equally between product capabilities and login. 0/100 HTTP 5xx. This sample covers those endpoints. |
| mTLS #143 | Official paired smoke passed on both 18443 and 18444, including rejection without a client certificate and a valid HTTP response with the approved certificate. |
| RS256 and PKCE S256 | Same-domain discovery and the live realm/client policy check passed. |
| Ingress #143 | HTTP 404 on /internal/, /admin/, /realms/master/, /realms/nonexistent/ and /auth/ on the public domain. HTTP 404 on the legacy IdP root, its blocked paths, /resources/ and finance-staging OIDC discovery. Deployment smoke also verified GET logout returns 405. |
| Target-window checks | Read-only live schema check found `history_l1.external_dispatch_claims` with FORCE RLS. The prior one-second restore establishes backup readability and the restored 011 policy in a disposable DB. Service and storage continuity were observed through rollout and the benchmark. |

## Live Qdrant comparison

Compared the running retrieval service with the same image running a temporary, non-root, network-disabled cold witness with reuse disabled. Both used the same deployed read-only assets. Request order alternated by pair. The witness was removed after measurement. The first measurement attempt corrected the extractor from the answer wrapper's ranking field to the private retrieval contract's `final_top10` field. Only verified pairs are counted below.

| Pair | Cold (s) | Reuse (s) | Ordered Top-10 and context hash |
| --- | ---: | ---: | --- |
| 1 | 52.8781 | 34.1348 | Exact |
| 2 | 42.2782 | 33.8654 | Exact |
| 3 | 41.6947 | 33.1348 | Exact |

Median cold and reuse times were 42.2782 and 33.8654 seconds. The median saving computed per pair was **8.5599 seconds**. The production Worker logged one open handle throughout the observed cache transitions, with sampled hits advancing from 0 to 1. Worker peak RSS at those log points was 1628216 KiB. Cgroup memory before the pairs and after each pair was 1566351360, 1718640640, 1726013440 and 1726107648 bytes. The recorded cgroup peak was 1727979520 bytes, about 1.61 GiB against the 6 GiB limit. No Worker failure event appeared in the active container logs.

The three selected retrieval queries establish parity and a speed improvement for this live smoke. The 100 public requests measure sampled HTTP health. Broader production and Phase 4 approval remain separate. **SPEC-V02-02** UI polish moves to the post-deploy bug-fix wave.
