# Phase 3 closure and bug ledger

This checkpoint closes the engineering work listed below on the deployed application revision `4bfe7601eb7018c344681ad8c69282f6f21c6c2e`, with `prompt-v20` and `grounded-cache-v29`. Acceptance by the supervisor and any separate Module 00/01 gates remain independent. See [the engine snapshot](PHASE3_ENGINE_SNAPSHOT.md) for runtime evidence.

## Resolved and verified in Phase 3

| Scope | Behavior and verification |
|---|---|
| Refresh and navigation | The active chat survives refresh through `?chat=<id>`, the owning folder expands, and the active item and title synchronize from signed detail. Per-chat scroll position is restored when switching chats. Covered by the Chrome history fixture. |
| Folder actions | Moving the active chat expands the destination and retains selection. Folder-menu “گفت‌وگوی جدید” creates the chat directly in the folder from both collapsed and expanded states. Chrome verified the absence of the standalone plus and horizontal overflow at 320px. |
| Message appearance and actions | Blue/slate focus and selection styles replaced the warm outlines. Both question and answer copy controls sit below the bubbles. Chrome verified their geometry and a single-line rendering of «سلام» at 320px. Retry is visible only on the latest eligible turn and disappears on a subsequent send. |
| Admission and Stop | The client and API track in-flight sends per conversation. A parallel chat can send while another is generating. Cancellation releases the slot and prevents a late result from being published. Covered by dispatch and cancellation regression tests. |
| Error outcomes | `TIMEOUT`, `UNUSABLE_RESPONSE`, `TEMPORARY_UNAVAILABLE`, `NOT_IN_SOURCES`, `NETWORK_OFFLINE`, and `QUOTA_OR_SESSION_EXPIRED` are distinct. Source abstention uses its own notice. Switching chats or a successful recovery clears transient banners. Genuine answer rejection records structured `reason` and `stage`. |
| Grounded presentation | `answer_presentation.py` preserves independently cited prose beside formula cards when a neighboring example has an unsupported number. Recovery for a valid provider wrapper and a completed answer at the token boundary still uses the source gate. The historical formula-only production payload was unavailable. |
| History streaming | The BFF streams successful list/detail pages with backpressure. A Node regression read three 40-turn pages larger than 4 MiB each. Chat ১৪ previously exceeded the 65,536-byte BFF cap. A read-only production replay returned HTTP 200 on both pages and all 31 messages. |

Last application verification used ESLint, TypeScript, 169 Node tests, the Chrome history fixture, production build, and `git diff --check`. The focused Python selection passed 114 tests and 86 subtests, with one quota test deselected due to local dependencies. The isolated API suite ran 315 unittest cases with two skips. Full local Phase 3 pytest discovery was blocked during dependency collection. Production smoke reported both API and Web active with zero startup errors on their new invocations.

## Open content and router bugs for prompt v21 / Phase 4

These examples are supervisor-reported observations. They were recorded for follow-up and were not replayed against the live model during this freeze.

| Item | Observed behavior | Closure criterion |
|---|---|---|
| Forced tangential pivot | «آقای پزشکیان» led to medical budgeting, «دستور پخت قورمه سبزی» to outsourcing, «چه کاری بلدی» to a 47.6-second jobs retrieval, and «چه میکنی؟» to a study/gymnastics chunk. | An intent-to-chunk relevance gate should stop drift after retrieval and reject superficial keyword matches with concise scope guidance. |
| Context-aware follow-ups | «چرا؟» and «چه بکنم؟» can be genuine follow-ups or incomplete standalone turns. | Test each with and without conversation history. Use the preceding turn only when it resolves the reference. Ask for clarification when it does not. |
| Colloquial identity and greeting leaks | Phrases such as «چه میکنی؟» and «چه کاری بلدی» can evade recognized patterns and invoke the expensive retrieval path. | Broaden conversational intent coverage and prove that these standalone variants bypass retrieval without swallowing financial questions. |

## Deferred to Phase 4 and backlog

- Incorporate Dr. Komeil Roudi’s `prompt-v20` review, referenced as `dr_roudi_review_v20.html`. The HTML was not found in the tracked tree at the checkpoint.
- Define the Agentic Financial Advisor persona, tone, and tree-based learning progression.
- Review SMTP password reset from the existing local `wip/spec-v02-7-smtp-reset` branch.
- Design file upload and parsing, allowed/disallowed links policy, and personalization and support settings.
- Evaluate the ONNX AVX2-capable host or GPU migration against the current CPU baseline and test it separately.
