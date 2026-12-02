# SPEC-V02-6C — Pilot stabilization

## CP-0 and CP-1

`phase3/completion` started at `d5f8a9ba2e57b36158975d3fe303ea50857ee398`. The local peeled stable tag `v0.2.6-arvan-100users-stable` and the origin peeled ref both pointed to that commit. The origin annotated object is `f8b100c524c5d287fabf8ea5f2b45ff380d63600`.

- **BUG-37.** The 5C witness was a contextual example request using two memory turns. The provider completed and a single quote repair ran. Evidence validation after repair still rejected the result, so the public projection showed a technical failure. A timeout is unsupported by this witness. The rejected provider text was unavailable. The App overlay now asks the retry to select a verbatim retrieved sentence and its original chunk number before forming a supported claim. For an example, it asks for an attested example or a grounded practical step with an explicit coverage gap. The provider bounds, citation evidence gate, and gateway-derived cache namespace are preserved. The synthetic replay tests both a valid correction and a second mismatch.
- **BUG-42.** Two API journal events at `2026-12-02T05:46:08Z` show list 503s after 91 and 119 ms. The PostgreSQL clone log contained two concurrent-update serialization errors in the session admission path at that same second, zero deadlocks and zero connection rejections in the surrounding six-second sample. This establishes the observed failure mechanism by timestamp and operation. The logs have no common PostgreSQL/API request ID. Product signed History creates a DB connection per attempt. List reads use a writable repeatable-read transaction for replay and coherent cursor pagination. A rolled-back admission conflict now retries list once with a fresh transaction, a fresh proof verification and the original request bytes. A repeated failure remains a 503. The journal adds bounded diagnosis fields.
- **BUG-05.** The historical generic generation exception cannot distinguish upstream failure modes. The current provider path allows 180 seconds per attempt within the shared 240-second retry budget, logs allowlisted HTTP statuses and classifies socket/transport timeouts. Its contract repair has a separate 45-second per-call cap within that budget. There was no evidence for a new timeout change.
- **BUG-21.** The detector matches the whole normalized input for social messages. Job-and-income prompts with substantive text do not meet that rule, including the greeting-prefixed regression. The exact historical symptom remains unverified. The 5B live witness took the financial route.
- **BUG-38.** The original debt prompt was already cached. The independent live miss, write, hit and cleanup witness is pending.

## Verification

- `python3 -B -m unittest discover -s tests/phase3/api -p test_arvan_live_dispatch.py` passed 27 tests. `python3 -B -m unittest discover -s tests/phase3/contracts -p test_history.py` passed 17.
- `npm --prefix apps/web run typecheck`, `npm --prefix apps/web run lint`, `NEXT_TELEMETRY_DISABLED=1 npm --prefix apps/web run build`, `TMPDIR=/tmp npm --prefix apps/web test` (159 tests), and `git diff --check` passed.
- The local signed API and turn-policy suites were blocked by missing Python dependencies. The hosted suites and operational gates remain pending. Supervisor acceptance remains separate.
