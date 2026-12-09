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

## Dr. Komeil Roudi’s prompt-v20 evaluation

The live evaluation recorded one approved item and four requiring revision. Dr. Roudi approved the response structure: a short restatement that clarifies the question, a structured answer using tables, steps, formulas or other formatting as useful, «نکتهٔ کلیدی» and «تلنگر» callouts, and a concise closing summary.

Prompt-v21 requires full explanations for each listed component, pillar or dimension, and step-by-step calculation, procedural and conceptual explanations with grounded examples and analogies. It uses «تلنگر» for a short reflection cue and requires the precise stage order and definitions from the retrieved evidence. Saved «هشدار» callouts retain their styling.

### Item 5 · پلکان توانمندی مالی

Read-only inspection of all 3,488 points in live Qdrant collection `rag_finance_phase2_dense_v1` confirmed that the immutable corpus SQLite file and the worker's active copy share SHA-256 `2835c3de93140865af5ef25a0b4310d63d573864cb804bec8853a0159ef29125`. The Lesson 2 payload (`book:adult-financial-literacy-course:fa-source`, `chunk:baseline_phase1_char_safe:retrieval:f811b8c35e5522fb48b68efd`) says verbatim:

```text
ناتوانی مالی؛
برای گذران زندگی همیشه بدهکارند و بدون قرض نمی‌توانند زندگی کنند.
نمی‌توانند بدهی‌های خود را پرداخت کنند و در نتیجه دوباره قرض می‌گیرند و قرض را با قرض پس می‌دهند.
تقلّای مالی؛
برای گذران زندگی قرض می‌گیرند اما می‌توانند بدهی خود را از درآمد آینده پرداخت کنند. آینده‌خواری می‌کنند.
```

The same order appears in `website:4A778FDE` (`chunk:baseline_phase1_char_safe:retrieval:a2d866c70399ab02681f24bd`) and `program:uni-tehran:episode-002` (`chunk:baseline_phase1_char_safe:retrieval:7fc03c5e153ef253b05a3f77`), which explicitly calls them levels one and two. The review assigns the loan-funded repayment case to «تقلای مالی» (first) and income-funded repayment to «ناتوانی مالی» (second). The opposite label mapping is present in the indexed source itself. The corpus audit establishes the source discrepancy, and the historical generation's retrieved context was unavailable for attribution of any additional paraphrasing. A corpus terminology update requires a source decision.

## Deferred to Phase 4 and backlog

- Define the Agentic Financial Advisor persona, tone, and tree-based learning progression.
- Review SMTP password reset from the existing local `wip/spec-v02-7-smtp-reset` branch.
- Design file upload and parsing, allowed/disallowed links policy, and personalization and support settings.
- Evaluate the ONNX AVX2-capable host or GPU migration against the current CPU baseline and test it separately.
