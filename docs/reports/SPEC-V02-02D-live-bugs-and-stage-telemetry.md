# SPEC-V02-02D — Live result diagnostics and chat corrections

Started at `56a32feed9d6a1da223c3c88caf94c6f34f0762a` on `phase3/completion`. The pilot was outside this change. See the [replay audit](SPEC-V02-02C-unanswered-replay-and-concurrency.md).

## Durable stage telemetry

The live dispatch opens a private SQLite telemetry database under its existing service state. The record contains the attempt ID, creation and terminal timestamps, bounded outcomes, and millisecond counters for executor queue, rewrite, retrieval, generation, final staging contract projection and answer save. Null counters indicate a stage did not write a sample. Queue time sums executor waits. Generation time includes the pinned producer's internal checks, and `contract_gate_ms` measures the final local projection. Busy responses occur before an attempt exists, so they use a separate admission row keyed by the authenticated server request ID. Outcomes include ANSWER, NO_ANSWER, CONVERSATIONAL, ENGINE_BUSY, CONTRACT_GATE_HELD, LIVE_TIMEOUT and bounded queue, execution or save errors. Text, raw exception details, identities and credentials are excluded. Telemetry write errors emit a fixed operational marker without changing the user result. An interrupted attempt may remain unfinished. No retrospective attribution to the 17 historical gaps is possible.

## Result gate and help routing

The hold text is reached when the live producer reports review issues, independently of whether the question is valid. The older, strict Product T3 validator is separate from this live projection. No rejected producer payload was available to attribute the historical examples to a specific condition. A reproducible projection edge case rejected a claim whose meaningful length fit the display limit because the provider added surrounding padding. The staging projection now trims display padding after producer checks and rejects blank claims, quotes or source IDs. Evidence strings remain byte-for-byte unchanged. Producer review flags still hold a response. Malformed staging projections are classified as CONTRACT_GATE_HELD. This change does not assert that padding caused the historical examples.

Three full-utterance Persian help patterns now return the existing local description of financial literacy, budgeting, debt management, saving and investing. A prompt with appended financial content remains on the retrieval path.

## Chat and verification

The History client gives recognized 503 ENGINE_BUSY responses specific Persian retry guidance. A restored user question with no stored result and no active attempt receives a neutral status bubble. Existing live answers and active progress take precedence.

Local Python quota/dispatch pytest passed 24 cases, with the HTTP 429 case deselected because the workstation lacks the pinned PyJWT dependency. Regression coverage includes telemetry reopening, busy correlation without an attempt, exclusion of question text, exact quote preservation, fail-closed review and the three help prompts. Hosted CI runs the complete dependency-backed suite. Local Web lint, typecheck and 144 unit tests passed. `git diff --check` passed.
