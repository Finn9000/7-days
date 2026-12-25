# Phase 4.2.2 implementation report: conversational continuity

Date: 2026-12-22. Scope: WP3, WP4, WP5, WP6 and WP7 of `PHASE_4_2_IMPLEMENTATION_PLAN.md`. WP8 and WP9 were delivered in 4.2.1; WP10, WP11 and WP12 were not started.

**Status:** Phase 4.2.2 is uncommitted and nothing was pushed. No live or paid API calls were made. The production model (`gpt-4.1-mini`) and its 300-token budget are unchanged.

## 1. Baseline and the Phase 4.2.1 checkpoint

**Starting state (before any change):**
- `master` was at `eac99e8`, with nothing staged.
- The working tree matched `PHASE_4_2_1_IMPLEMENTATION_REPORT.md`:
  - five modified app files (`conversation`, `dialogue_rules`, `emotion_map`, `game`, `mira_ai`);
  - the new test file;
  - three Phase 4.2 documents;
  - your four untouched reference items.
- No file had changed since the 4.2.1 report was written, and `.env` was last modified on 17 December.

**Checks re-run before committing:**

| Check | Result | Exit code |
|---|---|---|
| `python -W error::ResourceWarning -m unittest discover -s tests -t .` | 450 OK, 0 ResourceWarnings | 0 |
| `npx tsc --noEmit` | passed | 0 |
| `npm run build` | passed | 0 |
| `npm run test:endings` | 47/47 | 0 |
| `git diff --check` | clean | 0 |

**Secret scan:** no `.env` key, token or voice value appears in the files to be committed, and there are no `sk-` patterns.

**Phase 4.2.1 commit: `9b48943`** "feat: improve conversational grounding and dialogue quality".
- **9 files:** the 5 app files, `tests/test_phase42_conversation.py`, `PHASE_4_2_ARCHITECTURE_AUDIT.md`, `PHASE_4_2_IMPLEMENTATION_PLAN.md` and `PHASE_4_2_1_IMPLEMENTATION_REPORT.md`.
- **After the commit:** the working tree held only the four untracked reference items.
- **Baseline for 4.2.2:** `9b48943`.

## 2. Files changed in Phase 4.2.2 (uncommitted)

| File | Change |
|---|---|
| `app/conversation.py` | The new continuity section (references, follow-up types, question parts, topic stack, her questions, exact recall, new offline routes). `thread`, `read`, `block`, `after_line`, `fallback_key` and `fallback_lines` are extended. Earlier behaviour is kept wherever no new signal is present |
| `app/mira_ai.py` | 5 lines: a scripted line that asks again something already answered is skipped when another will do. A model reply that does so is kept, with an `asked again` diagnostic flag |
| `app/recall.py` | The heading of ON YOUR MIND now also says to keep to what each memory says and add no gestures, feelings, words or surroundings it doesn't mention |
| `tests/test_phase42_conversation.py` | 36 new tests and six labelled tables (section 9) |
| `PHASE_4_2_2_IMPLEMENTATION_REPORT.md` | This report (new) |

**Not touched:**
- `app/llm.py`, `app/mira_output.py`, `app/checks.py`;
- `app/persona.py` (secret levels and checks);
- `app/game.py`, `app/mansion.py`, `app/relationship.py`, `app/events.py`, `app/emotion.py`, `app/emotion_map.py`;
- voice files, the frontend, sprites and artwork, endings, the garden, navigation and `.env`.

The pipeline order is unchanged: talk → speak → read → recall → prompt → model → parse → sanitize → repeat/contradiction → fallback → face → state.

## 3. WP3: references and pronouns

**What is tracked.** After every exchange, `state["convo"]["mentions"]` records what each side named. Each entry has an id, the pronouns it can take, a kind, a subject, who said it and the exchange number. The list holds the last **8** mentions, and a mention can be referred to for **4** exchanges.
- The table of nameable things is closed and built from what the game already has: the portrait, the man in the portrait, the guest, Mira's mother and father, the roses, the garden, the fountain, the gate, the keys, the locks, the basement, the storage room, the seal, the house, tea, books, the woods, wolves, the village, the locket, rooms, and the player's relatives.
- Wording is read relative to the speaker: "my mother" from Mira is her mother; "my sister" (or "I have a sister") from the player is theirs.

**How a pronoun is resolved** (`resolve_refs`):
1. **Classes.** it, he, she and they, with their other forms. "this" and "that" only count at the end of a message ("Who painted that?"), and not after verbs of saying ("Why do you say that?").
2. **Dummy "it" is ignored** ("it's late", "is it true", "how's it going").
3. **Same message first.** A thing named earlier in the same message wins ("I have a sister. She…").
4. **Then earlier lines, newest first.** A candidate must take the pronoun, so "he" can't be the portrait.
5. **The words decide over recency.** Cue words narrow the kind of thing meant: *painted* means art, *planted* a plant, *open* a door, *brew* a drink, *wrote* a book, *died* or *happy* a person. In "Who painted it?" a portrait two lines back beats the hallway in her last line.
6. **A thing beats the place it is in.** In "the portrait in the hallway", "it" is the portrait.
7. **A tie is ambiguous, not a guess.** If two candidates still fit equally, the reference is marked ambiguous with the candidates named.

**What the reference changes:**
- **Subject.** The referent's subject becomes the subject of a message that has none of its own. This fixes audit finding A1: "Who painted it?" after the portrait is now about the portrait, not the guest.
- **Guarded referents stay guarded.** A guarded referent makes the question that kind: "him" for the guest makes it a guest question; "it" for the basement or seal makes it forbidden; "it" for the key makes it a key question; "her" for Mira's mother makes it painful. This only ever adds a guard, never removes one.
- **Model.** The model gets `By "it" they mean the portrait.`, or `By "it" they could mean the portrait or the fountain. If you can't tell which, ask them, briefly.`
- **Offline.** An ambiguous reference gets "Which do you mean, darling: the portrait or the fountain?" (or "Who do you mean?" for people). A question about the player's relative gets only what they said, e.g. "All you've told me is that you had a sister". Before, it was the unrelated "before the woods" line.
- **Nothing is invented.** Only things actually named in the conversation are candidates. With none that fits, there is no referent and the existing reading applies.

## 4. WP4: follow-up types

**How a type is assigned.** A short follow-up (at most 7 words, with no subject of its own) gets one of six types, checked in this order, after leading "but / so / oh / well" is stripped:

| Type | Examples |
|---|---|
| doubt | Really? Are you sure / serious? Is that (really) true? Seriously? You're joking. |
| reason | Why? Why not? How come? How so? What makes you say that? |
| event | What happened (next)? And then? Then what? What did he do? |
| who | Who? Who was it? Whose was it? |
| when | When? Since when? How long (ago)? What day? |
| elaborate | Tell me more. Go on. What do you mean? Like what? What else? Explain. |

**Words that are only the follow-up don't set a subject.** "How long ago?" used to be read as a question about her past, because "how long" is a past cue. Now it is a "when" follow-up on the current subject.

**The subject is kept.** "Why?", "Really?", "Go on" and "When?" stay on the open subject when her last line was still about it. "What happened?" and "Who?" may still move to something new her line brought up, as before; the existing brief example ("Because the outside world…" → "What happened?") still moves to *outside*.

**Model instruction per type:**
- reason: give the reason or say you won't;
- doubt: stand by it or admit teasing, without repeating it word for word;
- elaborate: one new detail;
- event: only what you saw or were told;
- who: name the person only if you know and may tell;
- when: give the time only if you know it, and invent no date.

**Offline.**
- "Really?", "When?" and "Who?" get a line of that type first.
- "Why?", "Go on" and "What happened?" get the subject's own lines first.
- Either way she uses a line she hasn't said recently. A run of seven follow-ups on the garden produced seven different lines (tested).
- "When?" with no date known gets an honest "I couldn't say exactly", never a made-up date.
- Guest follow-ups still go through the guest gate.

## 5. WP5: several questions and the topic stack

**Question parts** (`question_parts`):
- **Splitting.** A message is split on "?", on a comma or semicolon before a new question word ("…, and what…", "…; where…"), and on "and/or/but" directly before a question word or an auxiliary plus pronoun ("…and did you…").
- **What counts as a part.** A piece needs at least 2 words and must end in "?" or start like a question.
- **Limits.** At most **3** parts. A single question ("Do you like tea and cake?") gives none. The same question asked twice in a short form ("Was anyone here before me? Another guest?") also gives none.
- **Each part is read on its own:** its kind (ordinary, guest, forbidden, key, unknown, painful, meta) and its subject.

**What the model gets:**
- `They asked 2 things: (1) "Why do you keep the mansion locked" (2) "what happened to the previous guest". Answer each of them, briefly, in one reply (still at most 60 words).`
- Then each guarded part gets its own instruction, at the same level as before: `For (2): This touches the past of this house, which you keep entirely to yourself…`.
- The whole message's kind is unchanged, so every existing check and fallback still treats it as a guest question.
- **The model cannot get around the guard.** A test confirms that a reply disclosing the guest inside a two-part answer is still replaced.

**Offline:**
- She answers two parts, each from its own gated pool. For the brief's example at low Trust, the locks line is followed by the hidden-level guest line.
- The combined line is capped at 60 words.
- A part with no scripted answer gets "As for the rest, let me think on it."
- A message with an AI-talk part takes the existing AI-talk route.

**Topic stack:**
- `state["convo"]["stack"]` holds the last **3** subjects. A subject is forgotten after **10** exchanges.
- **Coming back by name:** naming a subject again that is still on the stack ("What about your roses?" after the locks) marks a return.
- **Coming back by cue:** "going back to what you said earlier" (and similar) returns to the previous subject. It is no longer misread as asking about a shared memory.
- **Model:** it gets "They are coming back to something you talked about earlier: garden. Pick it up where you left off", with what she already said on it.
- **Offline:** she says "Back to my garden, then?" and continues with a line she hasn't used yet.

## 6. WP6: her questions and their answers

**What is recorded:**
- `state["convo"]["asked"]` keeps her last **6** questions. Only a question her line *ends on* counts; a rhetorical "My roses?" mid-line does not.
- **Slots.** Family, work, origin and name questions get a slot, so "Is anyone at home waiting for you?" matches "Do you have any family waiting for you?". Other questions are matched by wording.

**When a message counts as an answer.** It is an answer if any of these hold:
- it reads as an answer;
- it states a fact in that slot;
- it is a statement with no subject of its own, or on the question's subject.

**When it does not count:**
- **A question of their own, a greeting, a joke or a change of subject** is never taken as an answer. Nothing is assumed.
- **A half-answer is marked incomplete:** "maybe", "I don't know", "I'd rather not", or a bare "yes" to a *what/where* question.
- **An answer is never turned into a fact.** Only their words are kept next to the question. A test checks that "yes" to the family question stores no fact or memory.

**What the model is told:**
- **Already answered:** `You already asked "Do you have any family waiting for you?" and they answered "I have a younger sister.". Don't ask it again; build on what they said.`
- **Incomplete:** that she may come back to it once, gently. This is shown for 3 exchanges.
- **Not answered:** `You had asked "…", but they didn't answer it. Don't assume an answer.`

**How repeats are handled:**
- **Offline:** a scripted line that re-asks an answered question is skipped when another line will do.
- **Model:** a reply that re-asks is **not rejected**. It is used and flagged `asked again` for diagnostics only, so a live benchmark can count it.

## 7. WP7: recall without embellishment

**When she is asked to recall** (a recall question, a question about what the player told her, a "what happened / when / who" follow-up, or a return to a subject), `[CONVERSATION]` lists the matching memories exactly as recorded, at most 4, each with how she knows it:

> What you actually remember about this, exactly as it is: Day 2 evening: You and the player had tea together (you saw this) | They told you today: "I'm a nurse". Bring up only these, as certain as each is marked; add no gestures, feelings, words, weather or places they don't mention, and keep a suspicion a guess.

**How the three kinds of knowledge stay apart:**
- Events keep their existing labels: "you saw this", "they told you", or "you only suspect this; you did not see it".
- The player's own statements are quoted in their own words.
- Suspicions are never relabelled. Offline recall still uses only seen or told events (tested).

**When there is nothing to recall:**
- If she has nothing on the subject, she is told to say she doesn't remember.
- If the player asks about something they never told her, she is told "They have never told you this. Say so; don't guess."

**Offline answers about the player.** "What do I do for a living?" now uses what the player said: "You said you were a nurse. I remember everything you tell me." If they said two things that conflict, she names both. If they never said, "You haven't told me that yet." This closes the offline half of audit finding B2.

**General rule for the model.** The ON YOUR MIND heading now tells the model to keep to what each memory says.

**Nothing is rejected for natural description.** Recall is guided by prompt wording only.

## 8. What the model sees, in size

Over a 12-message sample conversation, the new lines added on average about 80 characters per turn (roughly 20 tokens). The most was 300 characters, on the two-part guest question. Lines appear only when they apply.

## 9. Tests and exact results

**New tests:** 36 in `tests/test_phase42_conversation.py` (58 in the file in total), all offline, with model replies mocked.

| Area | Tests |
|---|---|
| WP3 | reference accuracy (main and held-out tables); the audit's portrait example; an ambiguous reference asks which; mentions bounded and expiring; guarded referents keep their guard; no pronoun keeps the existing reading; their relative gets only what they said |
| WP4 | follow-up accuracy (main and held-out); each type's instruction; follow-ups keep the subject; seven follow-ups never repeat a line; no invented date; guest follow-ups stay gated at low Trust |
| WP5 | multi-part accuracy (main and held-out); at most 3 parts; every part reaches the model with its own level and the 60-word limit; offline answers two parts with the guest guarded and ≤60 words; a guest disclosure inside a two-part model reply is still replaced |
| Topic stack | return by cue (and not misread as recall); return by naming; bounded at 3, expires after 10 exchanges |
| WP6 | question and answer kept; no re-ask (a paraphrase is caught, a different question is not); offline re-ask skipped; a model re-ask is kept and only flagged; no answer assumed (their own question, a change of subject); a half-answer can be revisited; an answer never becomes a fact; log bounded at 6 |
| WP7 | the exact memory and the no-embellishment rule reach the model (both in `[CONVERSATION]` and ON YOUR MIND); a suspicion stays labelled and offline recall doesn't state it; seen and told stay distinct; offline recall of the player's job, and an honest "never told me"; no-memory instruction |
| Save and state | an older save without the new fields still talks and stays JSON-saveable; reading changes no game state; stats unchanged |

**Results** (PROVIDER=mock, project `.venv`):

| Command | Result | Exit code |
|---|---|---|
| `python -m unittest discover -s tests -v` | **486 tests, OK** (0 failures, 0 errors) | **0** |
| `python -W error::ResourceWarning -m unittest discover -s tests -t .` | **486 OK, 0 ResourceWarnings** | **0** |
| `npx tsc --noEmit` | passed | 0 |
| `npm run build` | passed | 0 |
| `npm run test:endings` | **47/47** | 0 |

**All existing tests pass unchanged**, including the 4.1.1 fallback and secret tests and the 3.5 conversation tests. That holds after one fix during the work: a two-part message that asks the same guest question twice was first answered with the guest line twice. It is now read as one question.

## 10. Accuracy on the labelled sets

**How each set was built.**
- **Main tables:** written first. I fixed the code wherever a miss was a real gap, then re-scored.
- **Held-out tables:** written afterwards and scored once, before any further change.
- **Scoring:** each pronoun is one item, and a message with no referent to find counts as one item too.

| Set | Main table, first score | Main table, final | Held-out, first score | Held-out, final | Target |
|---|---|---|---|---|---|
| Reference resolution | 23/24 (96%) | **27/27 (100%)** | **15/15 (100%)** | 15/15 | ≥90% |
| Follow-up classification | 33/36 (92%) | **36/36 (100%)** | **17/19 (89.5%)** | 19/19 | ≥90% |
| Multi-part handling | 16/17 (94%) | **17/17 (100%)** | **9/10 (90%)** | 9/10 | ≥85% |

**What the first-score misses were, and what was fixed:**
- **"Then what?"** The word "then" was being stripped before matching. Fixed.
- **"How long ago?" and "How long has it been?"** "How long" counted as a subject (her past). Fixed: words that are only the follow-up don't set a subject.
- **"Did you cook dinner and did you eat already?"** Two real questions on one subject were collapsed into one. Fixed: only a short repeat is collapsed.
- **"What about it?" with Mira's opening line before it.** The case was labelled "nothing to refer to", but her opening line does name the woods. The case's setup was wrong, not the code, so the setup now has nothing in it to refer to.
- **Held-out "Are you serious?" and "Is that really true?"** Two doubt phrasings were missing. They were added after the held-out score was recorded, so the 89.5% above is the honest first measurement on unseen cases.
- **Held-out "Where is the gate key, and why won't you give it to me?"** Still scored as ordinary for its second part, because a pronoun inside one part doesn't take its guard from a thing named in another part. Not fixed (section 11). The whole message is still a key question, and the first part still gets the key instruction.

**What the scores measure.** All of these test the deterministic reading only (references, follow-up types, question parts), not model replies. They say nothing about how well a live model answers; that needs an approved live run. No fallback line was counted as a model success anywhere. The one mocked-model test that checks acceptance (the re-ask test) asserts `source == "ai"`, and the guest-disclosure test asserts `source == "fallback"`.

## 11. Regression risks and known limits

| Risk or limit | Notes |
|---|---|
| A wrong referent changes the subject | Only named things are candidates; ties are marked ambiguous; cue words come from a closed list; nothing is resolved after 4 exchanges |
| Pronouns across question parts | "…the gate key, and why won't you give it to me?": part 2 doesn't take the key's guard. The whole message is still a key question for every check and fallback |
| Plural "they" for two named people ("my sister and my brother… do they…") | Not supported. No referent is found, so nothing is guessed |
| Coverage of the thing table | Only things the game has. A new room or object needs a row |
| Follow-up patterns are English and phrase-based | Unusual phrasing is read as before (generic follow-up) |
| Answer matching | Precision-leaning. An answer on a new subject is not attached, so she may ask again later; that's the safer error |
| Prompt growth | About 20 tokens a turn on average, and lines only when they apply |
| Save compatibility | `mentions`, `stack` and `asked` are created on first use and bounded (8, 3, 6). Older saves load and save unchanged (tested) |
| The model's own replies | Guidance only. Whether the model follows it (answers both parts, doesn't re-ask, doesn't embellish) is unmeasured until a live run |

## 12. Confirmations

- **No live API calls.** All tests and probes used the mock provider and mocked replies.
- **Unchanged:** `.env` (last modified 2026-12-17), production model and token budget, ElevenLabs and voice files, artwork and sprites, endings, relationship calculations, the garden, navigation, game progression and the frontend.
- **Secret levels and checks** (`persona.py`, `checks.py`) are untouched. The new code only adds guards (guest, forbidden, key and painful referents) and never loosens one.

## 13. Git status

- **Branch:** `master`.
- **HEAD:** `9b48943` "feat: improve conversational grounding and dialogue quality" (Phase 4.2.1). `eac99e8`, `22ec947` and `059c00a` are below it; the `v1.0` tag is unchanged.
- **Modified, not staged:** `app/conversation.py`, `app/mira_ai.py`, `app/recall.py`, `tests/test_phase42_conversation.py`.
- **Untracked, new:** `PHASE_4_2_2_IMPLEMENTATION_REPORT.md`.
- **Untracked reference material (untouched):** `Mira visual overhaul plan.pdf`, `mira asset audit.pdf`, `supply_reference/`, `live2d_prep/`.

Phase 4.2.2 is left uncommitted. I've stopped here and await approval. Phase 4.2.3 has not been started.
