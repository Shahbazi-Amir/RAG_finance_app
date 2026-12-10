# SPEC-V02-01 — Worker-owned Qdrant Snapshot Reuse

**Production: NO-GO. Phase 4: LOCKED.**

## Reference and implementation

Started from `ecb543b471c3e147b677df11588a87b0e79e78dc` on `phase3/completion`. Read-only `git show` inspected the reference `9d0c4471ed8dbcf15624d1402d9d601c01cb5b6d` (SPEC-02C) benchmark report and harness. It reports 100/100 ordered Top-10 and Context Hash matches in the steady dataset run, and 15/15 matches, zero Recall@10 change and 9.569 s median paired saving in the interleaved experiment. The reference corpus and results remain separate from the App-side tests below.

The Arvan worker already used the CP45 startup overlay. The port makes its existing private Qdrant reuse lifecycle-aware in `infra/nb23-v4/worker_startup_state.py`. A serialized lease holds at most one cached client per worker and each process owns a distinct temporary directory. The key combines the source path, resolved path, pinned dense hash/collection and file identity/metadata. A changed source closes the old handle and deletes its scratch directory before opening another. Each new copy goes through the original frozen engine logical checks before publication. The worker checks for source drift during open and retains the frozen per-query verification path as fallback. A failed identity remains on the cold path until the source identity changes or the worker restarts. Unsupported staged entries never become a cached snapshot. Logging reports transitions, handle counts and sampled peak RSS without including questions or snapshot paths.

The engine SHA pin, retrieval scoring spans and response interface are preserved. The new code uses the existing overlay activation. Changes are confined to the overlay, `tests/phase3/foundation/test_nb23_snapshot_reuse.py`, this report and project state. The engine reference checkout was accessed with read-only Git commands. No live server was contacted.

## Parity, lifecycle and memory evidence

- `python3 -B -m unittest discover -s tests/phase3/foundation -p 'test_nb23_snapshot_reuse.py' -v` — four tests passed. The generated overlay matched the cold path for all 100 synthetic calls, including ordered Top-10, Context Hash and full fixture output. A separate small on-disk Qdrant collection matched 100/100 ordered Top-10 and Context Hash, with 28 KiB increase in sampled peak RSS across reused calls (32 MiB test ceiling).
- Tests cover 100 concurrent leases through eight threads, one active cached handle across 20 version swaps, invalid source fallback through the original verification, and refresh when the valid snapshot returns. They check handle close order, collected client objects and scratch directory cleanup. This verifies the bounded fixture lifecycle. Production RSS and full producer parity require an authorized test with the pinned engine assets.
- `python3 -B -m unittest discover -s tests/phase3/foundation -p 'test_*.py'` — 46 passed locally, with 20 KiB sampled peak RSS growth in the small Qdrant fixture on the second run. `git diff --check` passed.

## Hosted evidence and remaining validation

[Run 46167097366](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46167097366) at `c8170c5a85a8f2309014b957b836f1114605ffd0` finished 7/7 PASS: both PostgreSQL jobs, Python Security/API, Chromium, Firefox, WebKit and Staging/Image. Trivy recorded 0 CRITICAL / 0 HIGH for both API and Web images. The hosted Foundation suite ran 46 cases with one skip for the optional real-Qdrant fixture. Its synthetic port tests ran. The CI image job builds and scans API and Web, while real Qdrant fixture evidence comes from the local run. Full frozen-producer parity and realistic worker RSS remain a release-window verification item.

The port is implemented on `phase3/completion`. `SPEC-V02-02` remains queued for UI polish, with no change to the frozen tag or production/Phase 4 disposition.
