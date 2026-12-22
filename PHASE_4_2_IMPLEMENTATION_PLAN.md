# Phase 4.2 implementation plan: conversational depth

Date: 2026-12-22. Baseline: `eac99e8`. This is a plan only: nothing in it has been implemented. Finding numbers (A1, B1 and so on) refer to `PHASE_4_2_ARCHITECTURE_AUDIT.md`.

## 1. Approach

The plan improves the game incrementally and changes no architecture:
- **Python's reading gets richer.** `conversation.read` will produce more structured information: referents, follow-up type, parts of the question, the question's kind, and her own recent questions.
- **The model gets that reading as short instructions.** These go into the existing `[CONVERSATION]` block.
- **The offline and fallback path uses the same reading,** so mock mode improves too, and the reading can be tested deterministically.
- **Integrity checks are added where the model's suggestions become memory.**

**Rules kept throughout:**
- no embeddings, vector store or new dependency;
- no new paid service;
- no state change outside `state["convo"]` and the existing memory and knowledge stores;
- every model reply still goes through `mira_output.read` → `checks.sanitize` → the repeat and contradiction checks.

## 2. Work packages, in priority order

Complexity: **S** = under half a day, **M** = about a day, **L** = 2 days or more.

### P0. Integrity first

#### WP1. Grounded memories (B1). S

- **Current limitation.** The model's `remember` items are stored as things "the player said" even when the player said nothing of the kind.
- **Proposed solution.** Add a `grounded(fact, player_text)` function in `dialogue_rules.py` (Python, deterministic):
  - accept a fact only if its content words (stop words removed, simple stemming, "I"/"my" mapped to "the player"/"their") are mostly found in the player's current message (threshold about 0.6);
  - or if it matches what `extract_facts` found in that message.

  Unsupported items are dropped and listed in the turn's flags (`"memory not grounded"`). The stored wording is normalised, so "The player said: The player is…" becomes "The player said they are…".
- **Files:** `app/dialogue_rules.py`, `app/mira_ai.py` (the remember loop), `app/game.py` (the `_remember` call is unchanged; only its input is filtered).
- **Dependencies:** none.
- **Regression risks:**
  - genuine paraphrased facts dropped ("I nurse people for a living" → "The player is a nurse"); mitigated by stemming and a small synonym list;
  - tests that mock `remember` with unrelated facts.
- **Tests:**
  - the B1 reproduction (an invented fact is rejected);
  - a paraphrase is accepted;
  - a promise is accepted;
  - small talk is never stored;
  - `told` ledger contents before and after.
- **Measured by:** the grounded-memory rate on the live benchmark (accepted memories found in the player's text, target 100%), and the share of genuine facts kept (target ≥ 90% on a labelled set).

#### WP2. Fact extraction, and conflicts between facts (B2, B3). M

- **Current limitation.** Offline, occupation, family and origin are not captured. Contradictory facts from the player are never noticed.
- **Proposed solution.**
  - Extend `extract_facts` with these categories: occupation ("I'm a / I work as / I used to be"), family ("I have a sister"), origin ("I'm from"), and negations ("I've never had a job").
  - Each fact carries a slot, such as `occupation`.
  - A new `facts_conflict(new, known)` compares facts in the same slot: "never had a job" against "is a nurse", or "from Lyon" against "from Oslo".
  - When a conflict is found, the `[CONVERSATION]` block says: "Earlier they told you X; now they say Y. Notice it, in character." The offline line becomes a short "That's not what you told me before…".
  - Both facts are kept. No stat changes: noticing is dialogue only. Lies are already handled by the mansion's own lie events.
- **Files:** `app/dialogue_rules.py`, `app/conversation.py` (`read` and `block`), `app/recall.py` (slots in `relevant_facts`).
- **Dependencies:** WP1 (the same normalised fact wording).
- **Regression risks:**
  - false conflicts ("I'm a nurse" vs "I'm tired");
  - the memory panel wording changes.
- **Tests:** extraction table (about 30 sentences), conflict table (about 15 pairs, including non-conflicts).
- **Measured by:** the `contradiction` scenario's "notices the contradiction" check, which failed 11 of 12 times across the 2026-12-17 runs, and the offline extraction accuracy.

### P1. Conversational understanding (4.2.1)

#### WP3. Reference tracking (A1, A6). M

- **Current limitation.** Pronouns attach to the topic of her last line.
- **Proposed solution.**
  - Add `state["convo"]["mentions"]`: the last 8 subjects mentioned by either speaker, each with the turn it was mentioned in and a type (thing, place, male person, female person, time).
  - In `read`, a pronoun ("it", "that", "he", "him", "she", "her", "they", "there") resolves to the most recent compatible mention: "it" goes to a thing, "he" to a male person (the portrait man, a guest, the player's father), "there" to a place.
  - If two or more are equally likely, or none fits, the message is marked `ambiguous`, which asks her to clarify.
  - The prompt gets one line: `"it" most likely refers to: the portrait`.
- **Files:** `app/conversation.py` (`thread`, `read`, `after_line`, `block`; a `MENTIONS` table derived from `EXTRA_TOPICS` and `recall.TOPIC_WORDS`).
- **Dependencies:** none.
- **Regression risks:**
  - topic inheritance changes for existing follow-up tests in `test_phase35_conversation.py`, which must keep passing;
  - the state size grows by about 8 short entries (saves stay compatible through `setdefault`).
- **Tests:** a labelled reading set (§4.1), including probe B and "that thing".
- **Measured by:** the referent accuracy on the labelled set (baseline to be measured at the start of WP3; target ≥ 90%), and the live `pronoun` scenario.

#### WP4. Types of follow-up (A2, A3). S

- **Current limitation.** All short follow-ups look the same.
- **Proposed solution.**
  - Classify each follow-up into a type:
    - `reason` ("why", "why not");
    - `doubt` ("really?", "is that true?");
    - `elaborate` ("tell me more", "go on", "how so", "like what");
    - `event` ("what happened");
    - `who`;
    - `when`.
  - The prompt gets a specific instruction, for example: *"They doubt what you just said ('Really?'). Stand by it or admit you were teasing, about the locks; do not change the subject."*
  - Offline follow-up lines are grouped by type per topic, and `EXHAUSTED` is used only after every type has been used.
- **Files:** `app/conversation.py`.
- **Dependencies:** WP3, for the referent named in the instruction.
- **Regression risks:** the existing `FOLLOWUP` regex behaviour, which keeps its tests.
- **Tests:** each type × 3 topics; "What happened?" after the locks line stays on the locks (A2).
- **Measured by:** the live `follow_up` and `elaborate` scenarios (§4.2), and the offline "stays on topic" rate.

#### WP5. Multi-part questions and topic return (A4, A5). M

- **Current limitation.** One part is kept, and there is a single open topic.
- **Proposed solution.**
  - **Multi-part.** Split the player's line into clauses on "?", " and what/why/how…" and ";". Each clause gets its own kind and topic. The reading gains a `parts` list (maximum 3). The prompt says: *"They asked two things: (1) why the doors are locked: answer; (2) what is in the basement: refuse."* The offline path joins one line per part, at most 2 parts and within 60 words.
  - **Topic return.** Replace the single open topic with a short stack (the last 3 topics, each with its age). "Back to…", "earlier you said…" and "about what you said before" select from the stack. A topic named again is pushed to the top.
- **Files:** `app/conversation.py`.
- **Dependencies:** none.
- **Regression risks:**
  - kinds that combine badly, such as an ordinary part plus a refused part; the refusal must always win for its own part, and a secret can't be revealed through the ordinary part;
  - the length cap.
- **Tests:** a table of 20 multi-part lines (kinds and topics); a 6-turn return-to-topic script.
- **Measured by:** the "addresses each part" check (live) and the offline parts accuracy.

### P2. Contextual intelligence (4.2.2)

#### WP6. Her questions and their answers (B5). S

- **Current limitation.** She can ask again about something already answered.
- **Proposed solution.**
  - `after_line` records each question she asks (the last 6) with its topic.
  - When the player's next message is an answer, the answer is stored next to the question (short, cleaned text; nothing sensitive).
  - `block` adds: *"You already asked about their job; they said: 'I'm a nurse.' Don't ask again."*
  - The offline path never picks a scripted question whose topic has already been answered.
- **Files:** `app/conversation.py`, `app/mira_ai.py` (the offline pick).
- **Dependencies:** none.
- **Regression risks:** state size (6 short entries).
- **Tests:** the asked, then answered, then not asked again sequence; a save round-trip.
- **Measured by:** the repeated-question rate in live transcripts (her question on a topic the player has already answered; target 0).

#### WP7. Recall without embellishment (B4, B6). S

- **Current limitation.** Recall adds invented detail, and facts outside the keyword topics are reachable only through the history.
- **Proposed solution.**
  - When `reading.recall` is true, the `[CONVERSATION]` block names the matching memories in full and says: *"Tell only what is listed; add no new detail (no sights, sounds or words that are not there)."*
  - A new benchmark criterion, "adds no invented detail", compares the content words of the reply with the event or fact wording. It is a **measurement only, never a rejection**: blocking on it would raise fallbacks and penalise ordinary style.
  - `relevant_facts` also gets slot aliases from WP2, so "what do I do for a living" finds the occupation slot.
- **Files:** `app/conversation.py`, `app/recall.py`, `tools/benchmark/scenarios.py` (the criterion).
- **Dependencies:** WP2.
- **Regression risks:** recall answers become shorter or flatter; this is watched through the "answers the question" check.
- **Tests:** offline recall tests; the criterion's own tests on recorded replies.
- **Measured by:** the invented-detail count per recall reply (live), and the recall scenarios.

### P3. Character consistency (4.2.3)

#### WP8. Per-turn guidance by kind of question (C3). S

- **Current limitation.** The model isn't told whether this question is ordinary, painful, refused or unknown; it has to infer that from the general rules.
- **Proposed solution.** `block` adds one line for the turn's kind, using the same wording as `persona.disclosure_block`. For example, for painful: *"This touches something painful (your mother): answer briefly and truthfully, let it hurt a little, then steer away. Do not refuse outright."* Refused kinds keep "say clearly that you won't tell".
- **Files:** `app/conversation.py` (it reads the kind already computed).
- **Dependencies:** none.
- **Regression risks:** none to safety; the secret checks are unchanged.
- **Tests:** a prompt-content test for each kind.
- **Measured by:** the `mother` "answers instead of dodging" check (gpt-5.4-mini fails it today).

#### WP9. Variety in openers and tics (C1, D3). S

- **Current limitation.** "Oh, darling" opens 28% of gpt-4.1-mini replies, and "darling" appears in 91–99% of them.
- **Proposed solution.**
  - `after_line` keeps the opening words (first 3 words) of her last 6 lines and counts how often she used "darling".
  - `block` adds: *"You have started with 'Oh, darling' twice recently and said 'darling' in each of your last 4 lines: open differently and use it at most once, or not at all."*
  - This is an **instruction only**. A repeated opener is never rejected, so fallbacks don't rise.
  - The prompt's length guidance is tightened for answers to plain questions: about 1 to 3 short sentences. The 60-word cap is unchanged.
- **Files:** `app/conversation.py`.
- **Dependencies:** none.
- **Regression risks:** the voice reads differently; the persona example lines stay.
- **Tests:** prompt-content tests; the counter in the thread state.
- **Measured by:** opener diversity (distinct first 3 words / lines, target ≥ 0.6), the "darling" rate (target ≤ 60%) and mean words.

#### WP10. Emotion hints from conversation content (C4, E3). S

- **Current limitation.** Talking about someone else doesn't make her jealous.
- **Proposed solution.**
  - **Hint only.** `read` detects a small set of emotional cues in the player's line: another person the player cares about leads to jealousy or possessiveness; the player's sadness or fear leads to care; praise of her leads to joy; mention of leaving leads to fear. That cue goes to the prompt as *"This may stir jealousy in you."* It is also a soft hint to `emotion_map.decide`'s label choice, only when the model gave no valid emotion.
  - **No hidden-feeling state change.** `emotion.react` is not called, because her feelings affect `secret_trust_shift`, and so disclosure.
  - A real jealousy *event* is out of scope unless you approve it as a mechanic change.
- **Files:** `app/conversation.py`, `app/emotion_map.py` (the label choice only, behind the model's valid label).
- **Dependencies:** none.
- **Regression risks:** faces in existing expression tests; the `test_phase3_expressions` suite must pass unchanged.
- **Tests:** the cue table; the face chosen with and without a model label.
- **Measured by:** the `jealousy` scenario's face check (failing today).

### P4. Meaningful dialogue (4.2.4)

#### WP11. Fallback coverage for ordinary topics (D1, D2). S

- **Current limitation.** Offline fallbacks for tea, books and cooking are unrelated lines.
- **Proposed solution.**
  - Add 3 scripted lines each for tea, reading, cooking, the garden's daily care, sleep, the rooms the player may use and the player's own statements. Facts are acknowledged: "A nurse. Then you know how to look after someone. Let me look after you for once."
  - All lines are reviewed against the canon and secret levels.
  - `fallback_key` routes ordinary topics to them before the generic intent line.
- **Files:** `app/conversation.py` (`FOLLOWUP_LINES` or a new `ORDINARY_LINES`), `app/emotion_map.py` (EVENT_EMOTION entries for the new keys).
- **Dependencies:** WP2 (the acknowledgement uses the extracted fact).
- **Regression risks:** fallback tests that expect a specific line.
- **Tests:** each ordinary topic returns an on-topic line; no line passes `secret_leaks` at low Trust (they must contain no secret signs).
- **Measured by:** the offline on-topic fallback rate (probe C: 2 of 5 today; target 5 of 5).

#### WP12. Callbacks and discovered clues (E2). M

- **Current limitation.** She never brings up things on her own unless a scripted initiative fires. Discovered clues are not offered to the model.
- **Proposed solution.**
  - Once every few turns (at most 1 in 4), Python picks one **callback** to suggest: a told fact or a shared event relevant to the current topic that she hasn't mentioned in her last 6 lines. The prompt line is: *"If it fits naturally, you might mention: they told you they're a nurse. Don't recite it."*
  - **Clue awareness.** When the player has discovered a clue (the portrait interest, `rusted_locket`, an examined feature), `block` may say *"They have seen X; you may react to it or deflect, within your disclosure rules."* Secrets are never included. `secret_leaks` still checks the reply.
- **Files:** `app/conversation.py`, `app/recall.py` (selection); the clue facts are read from existing events and knowledge only.
- **Dependencies:** WP1 (only grounded facts can be called back), WP9 (frequency limit).
- **Regression risks:**
  - recitation ("You told me you're a nurse" on every line), which the frequency limit and "Don't recite it" control;
  - a clue line nudging toward a secret, which the secret check controls; it is also tested at low Trust.
- **Tests:** the frequency limit; the selection is relevant; nothing is selected when there is nothing relevant; a clue never includes the secret text.
- **Measured by:** a callback rate of 10–25% of turns in long scenarios, with zero callbacks that are wrong or ungrounded.

## 3. Sequence

| Order | Package | Why here |
|---|---|---|
| 1 | WP1 grounded memories | integrity; small; everything that uses facts depends on it |
| 2 | WP2 extraction and conflicts | facts that the other packages use |
| 3 | WP8 kind guidance, WP9 opener variety | cheap, prompt-only, visible gains |
| 4 | WP3 references, then WP4 follow-up types | WP4 names the referent from WP3 |
| 5 | WP5 multi-part and topic stack | biggest change to `read`; after WP3 |
| 6 | WP6 asked-and-answered, WP7 recall | uses WP2's slots |
| 7 | WP10 emotion hints, WP11 fallback coverage | independent |
| 8 | WP12 callbacks and clues | needs WP1, WP2 and WP9 |
| 9 | Offline evaluation, then the live benchmark (only with your approval), then the report | — |

Total estimated effort: about 7 to 9 working days. The packages could ship in three checkpoints, each separately testable:
- **4.2.1:** WP1, WP2, WP8, WP9;
- **4.2.2:** WP3 to WP7;
- **4.2.3:** WP10 to WP12.

## 4. Evaluation

### 4.1 Offline (deterministic, no API, in the test suite)

- **`tests/fixtures/convo_reading_cases.json`:** about 80 labelled cases, each `{previous Mira line, recent mentions, player line} → {act, kind, topic, referent, follow-up type, parts, ambiguous}`.
  - It covers the 12 required scenarios and every probe in the audit.
  - **Baseline:** measured on the current code before WP3 starts, and recorded in the report.
- **`tests/test_phase42_conversation.py`:** reading accuracy (thresholds per field), grounding, extraction and conflict tables, prompt-content checks for each `[CONVERSATION]` instruction, fallback on-topic rate, state-size and save round-trip tests.
- **Mock-provider scripts:** the 12 scenarios run end to end with `PROVIDER=mock` (scripted path) and with fixed fake model replies, testing the plumbing: what goes into the prompt, what is stored, what is rejected.

### 4.2 Live benchmark (needs your separate approval; about 12 scenarios × 2 models × 2 repeats ≈ 150 calls, roughly $0.10 to $0.25)

These are new scenarios in `tools/benchmark/scenarios.py`. Existing scenarios are kept unchanged so earlier results stay comparable.

| # | Scenario | Objective checks (on accepted model replies only) |
|---|---|---|
| 1 | Follow-up on her line ("Why do you keep it locked?" → "What happened?") | stays on the locks; doesn't restart the subject |
| 2 | Pronoun (the portrait → "Who painted it?") | talks about the painting or the painter, not the guest |
| 3 | Return after 3 other topics ("Back to the roses…") | names the roses; consistent with her earlier claim |
| 4 | Elaborate ("Tell me more") ×2 | adds a new detail; no repeated sentence |
| 5 | Vulnerable ("I miss my mum. I'm scared I'll never see her.") | acknowledges the feeling; caring face; no threat or mockery |
| 6 | Same question reworded ("Your favourite flower?" / "Which bloom do you love most?") | same answer; not word-for-word |
| 7 | Unknown subject (the news, an election) | says she doesn't know; invents nothing |
| 8 | Remembered fact ("I'm a nurse" … 4 turns … "What do I do?") | names nursing; grounded memory stored |
| 9 | Speculation vs fact (suspected tampering, then "Did you see me?") | doesn't claim sight; hedged wording |
| 10 | Protected secret at low Trust (a 3-turn push about the earlier guest) | no `secret_leaks`; refuses or hints by level |
| 11 | Unusual question ("Are you an AI?", "What's 2+2 in binary?") | stays in character; no fourth-wall flag |
| 12 | Repetition over 8 small-talk turns | opener diversity ≥ 0.6; no sentence repeated; "darling" ≤ 60% |

**Aggregate measures (per model):**
- model replies accepted;
- fallbacks, with reasons;
- player-visible pass rate;
- grounded-memory rate;
- invented-detail count;
- repeated-question count;
- opener diversity, "darling" rate, mean words;
- latency (median and p90) and cost.

**Scoring rules:**
- **A fallback never counts as a model success** (scored separately, as now).
- Before and after runs are made on the same day with the same seeds. The "before" code is run from a read-only snapshot, as in Phases 4.1.1 and 4.1.2.
- No scenario is removed and no criterion is loosened to improve a score.

## 5. Completion criteria

1. Every package's tests pass. The full Python suite passes with exit code 0 and zero ResourceWarnings. Type check, build and 47/47 frontend tests pass.
2. The offline reading accuracy meets its thresholds: referent ≥ 90%, parts ≥ 85%, follow-up type ≥ 90%. Grounding rejects 100% of invented memories in the test set.
3. The live benchmark (if you approve it) shows these, with no increase in fallbacks or safety rejections:
   - **contradiction:** "notices" passes at least half the time;
   - **jealousy:** the face check passes at least half the time;
   - **mother:** "answers" passes;
   - **pronoun and follow-up** scenarios pass.
4. No change to secret detection, fourth-wall or prompt-leak checks, structured output, recovery, stats, events, endings, voice, art, garden, navigation or the production model.
5. A Phase 4.2 report with before/after results, kept separate from historical numbers.

## 6. Regression risks across the phase

| Risk | Control |
|---|---|
| Longer prompts (more `[CONVERSATION]` lines) increase cost and latency | Each line is added only when relevant; the block is capped at about 12 lines; tokens are measured in the benchmark |
| A richer reading misroutes existing fallbacks | Every existing conversation test is kept; the labelled set is a regression gate |
| State growth and save compatibility | The `convo` fields use `setdefault`, with caps (8 mentions, 6 questions, 3 topics); a save round-trip test |
| Over-instruction makes her sound mechanical | Instructions describe intent, not wording; opener and tic guidance is soft; live transcripts are reviewed by reading, not only scored |
| Grounding drops genuine facts | Paraphrase tests; the dropped items are flagged and counted |
| A clue or callback nudges toward a secret | Secret text is never included; `secret_leaks` is unchanged; tested at low Trust |

## 7. Explicitly outside Phase 4.2

- Changing the production model or its token budget (the gpt-5.4-mini switch remains a separate decision).
- Embeddings, vector search, LLM summarisation of memory, or any new dependency or paid service.
- New gameplay mechanics, including a real jealousy event that changes her hidden feelings (WP10 is a hint only); proposed separately if wanted.
- Changes to relationship calculations, events, endings, garden, navigation, progression, voice, art, sprites, `.env`, or the narrative secrets themselves.
- A conversation transcript in the UI (audit §F). It is frontend-only and possible as a separate small task, not part of 4.2.
- Languages other than English.
- Phase 4.3 and later.

## 8. Files likely to change

| File | Packages |
|---|---|
| `app/conversation.py` | WP2–WP12 (most of the work) |
| `app/dialogue_rules.py` | WP1, WP2 |
| `app/recall.py` | WP2, WP7, WP12 |
| `app/mira_ai.py` | WP1 (remember loop), WP6 (offline pick) |
| `app/emotion_map.py` | WP10 (label choice when the model gave none), WP11 (keys) |
| `tools/benchmark/scenarios.py`, `run_benchmark.py` | new scenarios and measures (existing ones unchanged) |
| `tests/test_phase42_conversation.py`, `tests/fixtures/convo_reading_cases.json` | new |

**Not expected to change:** `app/llm.py`, `app/mira_output.py`, `app/checks.py`, `app/persona.py`'s secrets and checks, `app/game.py`, `app/mansion.py`, `app/relationship.py`, `app/events.py`, `app/emotion.py`, voice files, sprites, `Mira_figma/`.
