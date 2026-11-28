# OWNER DECISIONS — Phase 3 Readiness & Isolated Verification (2026-11-27)

- **Date Approved:** 2026-11-27
- **Approved By:** امیر شهبازی آراللو (Primary Owner)
- **Active Branch:** `phase3/completion` (Baseline: `1865994a81bcf37706636d9892f2ae313d125c7b`)
- **Frozen Live Pilot Tag:** `v0.1-arvan-100users-live` (`4edadd3e784e1f9500dd9da8d4b6f6e40833cd13`, untouched; no merge or deploy from `phase3/completion`)
- **Release Disposition:** `Production: NO-GO` | `Phase 4: LOCKED`

## Approved Decisions (6 Items)

1. **Named Operational Owners (Ops / Security / DBA / UAT / Release / Hypercare):**
   - **امیر شهبازی آراللو (Primary Owner)** is assigned as the named owner for all six roles until a dedicated operations team is formed.

2. **Approved SLO & Workload Targets:**
   - Monthly availability: `>= 99.5%`
   - Non-engine API latency (health, history, auth): `p95 <= 500ms`
   - Server error rate (`5xx`): `< 1%`
   - Approved pilot/staging workload profile: `100` invited users (up to `10` concurrent users).

3. **Disaster Recovery Targets (RPO / RTO):**
   - `RPO <= 24 hours` (scheduled daily PostgreSQL backup; tightened to `<= 15 minutes` once WAL/PITR archiving is enabled)
   - `RTO <= 2 hours` for full service and database restoration.

4. **Hypercare Window & Incident SLA:**
   - Post-Go-Live Hypercare period: `14 days`
   - Initial response SLA: `P0 / Security <= 30 minutes`, `P1 <= 4 hours`.

5. **Isolated Change Window & Immediate Rollback Criteria:**
   - Maintenance / change window: **Thursday/Friday 02:00–05:00 Tehran time (IRST)**
   - Immediate rollback trigger: any failure in `#143` security smoke checks or `5xx` error rate exceeding `2%`.

6. **Isolated Verification Environment (`SPEC-P3-09`) & Confirmed Deferrals:**
   - Execute `SPEC-P3-09` on isolated **GitHub Actions (`ubuntu-latest`)** with zero connectivity or credentials to the live Arvan server.
   - Confirmed deferrals remain in effect:
     - Password reset via SMTP: `DEFERRED` to post-pilot / Phase 4 (manual Keycloak admin reset remains active).
     - Corpus typo (`واریس ← واریز`) and index rebuild: `DEFERRED` to Priority 4 in `RAG_finance` (Owner: Codex-2).

## SPEC-P3-11 addendum — App-only governance and engine baseline

Approval recorded from the owner instructions for SPEC-P3-11. Approver: امیر شهبازی آراللو (Primary Owner). Owner-specified approval date: 2026-11-27.

7. **App-only governance approval.** The owner approves the Phase 3 App-only architecture, scope, SLO and applicable ADRs for this baseline, and signs the governance and other nontechnical requirements within the owner's authority for P3M01–P3M06, P3M16, P3M18, P3M19 and P3M21. Release control requires a test report, immutable image digest, migration verification and explicit release approval. This approval covers policy and ownership. Technical evidence, upstream Gate dependencies and supervisor acceptance are recorded separately. **Production: NO-GO. Phase 4: LOCKED.**

8. **NB23-v4 baseline and Track 4 waiver.** The owner selects the live-frozen `NB23-v4` App-side integration under `infra/nb23-v4/`, as found at `v0.1-arvan-100users-live` commit `4edadd3e784e1f9500dd9da8d4b6f6e40833cd13`, tree `ed2df0b52510e9ec58e50f86d73fcf8fde1077bf`. Future recall and knowledge-quality uplift goes to Codex-2 Track 4. Existing baseline regression, provenance, safety, authoritative release acceptance and operational controls remain acceptance requirements. The Git tree identifies the App-side integration. External engine assets and their authoritative release manifest still require separate verification.

## SPEC-P3-14 — Owner Tailoring & Waiver

Decision supplied in SPEC-P3-14 by امیر شهبازی آراللو (Primary Owner), dated 2026-11-27.

### A. NB23-v4 baseline acceptance and Gate closure scope

The owner accepts the frozen NB23-v4 baseline for Phase 3 planning and signs off the owner decision for P3M00. Use that baseline to reconcile P3M00 and all 16 category-A Gates. The owner approval removes the baseline-selection decision from the P3M01–P3M03 dependency chain. Technical closure of P3M00 still requires the authoritative release manifest, asset hashes and executable contract, locator and attribution witnesses. Record the downstream Gate outcomes against the evidence for each. Future recall and knowledge-quality uplift remains assigned to Codex-2 Track 4 under the prior waiver.

### B. Target environment evidence

Apply `DEFERRED_TO_V0.2_DEPLOY_WINDOW` to criteria that require the live Arvan target, including 011 recovery, target environment security baseline and target-stack storage durability. Execute these in the separately authorized `v0.2-arvan-100users-fast` deployment window alongside Qdrant Snapshot Reuse. They are outside the coding-rail closure criteria and remain required for the next deployment disposition.

### C. Post-pilot organizational evidence

Apply `OWNER_WAIVED_TO_POST_PILOT` to the formal architecture approval ceremony, end-to-end organizational tracing and alert delivery, dependency-cycle review, organizational privacy assessment and incident-runbook approval until after the pilot / Phase 4. The waiver leaves baseline functional, security and privacy behavior requirements in effect. Production stays `NO-GO`, Phase 4 stays `LOCKED`, and the frozen pilot and #143 requirements remain in force.
