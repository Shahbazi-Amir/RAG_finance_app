# SPEC-P3-14 — NB23-v4 tailoring and Gate reconciliation

**Production: NO-GO. Phase 4: LOCKED.**

## Baseline, authority and evidence

- Branch `phase3/completion`, starting SHA `847fdc43d151dd09aa2a3d564e18df5ae6c1cca3`. The tested runtime baseline is `225cd29a5451f61b20581a22143067ac4559ae6a`. [Run 46104453013](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46104453013) passed seven jobs. The [P3-13 report](SPEC-P3-13-app-only-10-gates-closure.md) links the jobs and records Trivy 0 CRITICAL / 0 HIGH on both images, source and image SBOMs, non-root image startup/restart, and populated 011 and persisted owner replay checks after PostgreSQL restart.
- `git rev-parse HEAD:infra/nb23-v4 v0.1-arvan-100users-live:infra/nb23-v4 'v0.1-arvan-100users-live^{}'` returned the same App-side NB23-v4 tree `ed2df0b52510e9ec58e50f86d73fcf8fde1077bf` twice and frozen commit `4edadd3e784e1f9500dd9da8d4b6f6e40833cd13`. The tree identifies the integration code. P3M00 still requires independent evidence for the upstream release and assets.
- Sources: [canonical criteria](../../coordination/phase3_checklist.md), [P3-00 audit](SPEC-P3-00-phase3-audit.md), [P3-00–08 evidence index](SPEC-P3-08-production-readiness-handoff.md), [P3-10 CI reconciliation](SPEC-P3-10-ci-evidence-reconciliation.md), [P3-11 producer crosswalk](SPEC-P3-11-app-gates-closure-and-nb23-pin.md), [P3-12 image receipt](SPEC-P3-12-image-hardening-and-ci-green.md) and the [owner decision](../../coordination/OWNER_DECISIONS_20261127.md#spec-p3-14--owner-tailoring--waiver).
- Each Gate has one technical status. A deferral or waiver in the last column applies to the named criterion only. Owner approval of the pinned baseline resolves baseline selection, while technical P3M00 acceptance still requires the canonical witnesses for release hashes, producer contracts, locators and attribution. No authoritative receipt supporting `accepted_for_phase3=true` was established in the reviewed evidence.

## Matrix of 26 Gates

| Gate | Category | Technical status | Bounded evidence and outstanding acceptance | Tailored criterion |
| --- | --- | --- | --- | --- |
| P3M00 | A | PENDING | Owner approval and frozen integration tree recorded. Need authoritative release manifest and asset hashes plus verified real contract, locators, attribution and smoke, followed by acceptance. | — |
| P3M01 | App-only | PARTIAL | Owner approved architecture, scope, ADRs and SLO for the pilot baseline. Technical M00 and supervisor acceptance remain open. | OWNER_WAIVED_TO_POST_PILOT: formal architecture approval ceremony. |
| P3M02 | App-only | PARTIAL | P3-13 clean build, exact-source SBOMs, bounded tracked-text scan and Trivy 0/0. M01 and broader credential/dependency evidence remain open. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: live target security baseline and environment manifest. |
| P3M03 | App-only | PARTIAL | P3-13 contracts and Foundation passed. M01/M02 and supervisor acceptance remain open. | OWNER_WAIVED_TO_POST_PILOT: full dependency-cycle review. |
| P3M04 | App-only | PARTIAL | CI migration 001–011, populated 011 restart/replay, prior rollback, FK, plan and logical restore evidence. M03 and retention sign-off still apply. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: target 011 recovery. |
| P3M05 | App-only | PARTIAL | Isolated Keycloak, signed session, revoke/mTLS and browser logout. M03/M04 and complete protected-route and log coverage remain open. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: live auth and log checks. |
| P3M06 | App-only | PARTIAL | CI owner A/B, role and RLS probes, plus persisted replay. M04/M05 and full target role/table matrix remain open. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: live role and isolation checks. |
| P3M07 | A | PENDING | Offline loader evidence is bounded. Need accepted manifest and actual readiness denial and rollback without rebuilding the index. | — |
| P3M08 | A | PARTIAL | Offline adapter and API evidence. Need actual pinned-runtime retrieval parity and misattribution checks. | Future Recall uplift goes to Track 4; baseline tolerance remains. |
| P3M09 | A | PARTIAL | Offline response/error checks. Need real gateway and provider/cost guard evidence. | — |
| P3M10 | A | PARTIAL | Signed fixture and offline failure checks. Need actual Answers with complete version, execution, citations and safety evidence. | — |
| P3M11 | A | PARTIAL | Offline citation and attribution checks. Need verified pinned-baseline sources, locators and attribution targets. | Future knowledge-quality uplift goes to Track 4; baseline correctness remains. |
| P3M12 | A | PARTIAL | Offline policy checks. Need approved real safety suite and no-answer F1. | — |
| P3M13 | A | PARTIAL | Hosted API and signed sessions. Need complete producer-backed contract, authorization and error coverage. | — |
| P3M14 | A | PARTIAL | CI passed three-browser History and Chromium logout. Need full real Login–Chat–Citation–History and mobile attribution. | — |
| P3M15 | A | PARTIAL | Signed History A/B and revoke checks. Need real product consistency, policy deletion and feedback trace. | — |
| P3M16 | App-only | PARTIAL | Lab log guards and alert transition contracts passed. Need complete secret/PII audit and upstream M13–M15. | OWNER_WAIVED_TO_POST_PILOT: end-to-end organizational tracing and alert delivery. DEFERRED_TO_V0.2_DEPLOY_WINDOW: target log audit. |
| P3M17 | A | PARTIAL | CI HTTP 429 and policy checks. Need cache isolation, bypass and stale citations across real release changes. | — |
| P3M18 | App-only | PARTIAL | CI images, SBOMs, 0/0 scan, non-root restart and isolated DB persistence. Need cross-build reproducibility and prerequisite acceptance. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: target-stack mounted-storage durability. |
| P3M19 | App-only | PARTIAL | Owner approved release prerequisites, CI verifies source SHA and publishes evidence. Need production release control enforcement and M02–M18 acceptance. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: target release precondition checks. |
| P3M20 | A | PARTIAL | Frozen #143 pilot receipt and isolated deploy dry-run. Need producer-backed critical E2E, signed UAT and issue disposition. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: live target rebuild and verification. |
| P3M21 | App-only | PARTIAL | CI Trivy 0/0, mTLS and bounded isolation and auth. Need target privacy/security behavior and M05/M06/M20. | OWNER_WAIVED_TO_POST_PILOT: organizational privacy assessment and incident-runbook approval. DEFERRED_TO_V0.2_DEPLOY_WINDOW: live technical security and isolation evidence. |
| P3M22 | A | PARTIAL | Logical and populated DB restore evidence and approved RPO/RTO. Need timed whole-service restore with knowledge assets and sign-off. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: target restoration witness. |
| P3M23 | A | PARTIAL | Historical loopback load and signed workload/SLO. Need representative E2E load, soak and failure evidence. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: target workload witness. |
| P3M24 | A | PENDING | Owner decision remains NO-GO. Need release and rollback evidence, verified backup, UAT, closed P0s, monitoring and separate approval. | DEFERRED_TO_V0.2_DEPLOY_WINDOW: live release checks if authorized. |
| P3M25 | A | PENDING | Named owner, SLA and 14-day plan. Need actual authorized go-live, Hypercare metrics, incident closure, training and signed handoff. | — |

| Exclusive technical status or whole-Gate disposition | Gates |
| --- | ---: |
| DONE | 0 |
| DEFERRED_TO_V0.2_DEPLOY_WINDOW | 0 |
| OWNER_WAIVED_TO_POST_PILOT | 0 |
| PARTIAL | 22 |
| PENDING | 4 |
| **Total** | **26** |

Deferred and waived criteria are listed in the matrix and retain the parent Gate status. Across the 16 category-A Gates, 12 are PARTIAL and four PENDING. All ten App-only Gates remain PARTIAL.

## Next-release readiness

The mandatory Qdrant Snapshot Reuse and UI-polish work is ready for scoping against the pinned baseline. Execution remains queued until coding-rail closure, and the matrix records why that closure cannot yet be declared. The next live window requires separate authorization and the deferred acceptance evidence. See [Project State](../PROJECT_STATE.md).
