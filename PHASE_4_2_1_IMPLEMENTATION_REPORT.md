# Phase 4.2.1 implementation report: memory integrity, facts and character quality

Date: 2026-12-22. Baseline: `master` at `eac99e8`.

**Scope:** WP1, WP2, WP8 and WP9 of `PHASE_4_2_IMPLEMENTATION_PLAN.md`, and nothing beyond them. WP3 to WP12 have not been started.

**Status:**
- nothing is committed or pushed, and no live or paid API calls were made;
- the production model (`gpt-4.1-mini`) and its 300-token budget are unchanged;
- `.env` is untouched.

## Summary

- **WP1, grounded memories.** A fact the model asks Mira to remember is now kept only when the player's own message states it. An invented job, history, promise or relative is rejected, along with a fact about someone else or a fact the player only asked about. Rejections are recorded for diagnostics and never shown to the player.
  - **Replay against real data.** I ran the check on all 411 distinct model-proposed memories in the saved 2026-12-17 benchmark output. It kept 51 and rejected 360. Most rejected items were never things the player said, for example "The player is in the Living Room", "Found player collapsed in woods" and "Gave seven days to prove love". **Before this change, all of them were stored as "The player said: …".**
- **WP2, facts and contradictions.** Python now extracts jobs (current, past and none), relatives, siblings or none, and origin, each under a named slot. When a new statement contradicts an earlier one ("I'm a nurse" … "I've never had a job"), the model is told about it in the `[CONVERSATION]` block. The scripted line names the earlier claim ("You said you were a nurse. Which is it?"). Both statements stay recorded, and no stats or events change.
- **WP8, guidance by question kind.** The `[CONVERSATION]` block now names the kind of the current question: ordinary, painful, closed room, key, unknown, AI talk, or the guest at its disclosure level. It uses the same rules as before, worded for this turn.
- **WP9, variety.** If two of her last four lines open the same way, or three of the last four say "darling", the model gets a soft note to vary. Nothing is ever rejected for style, and "darling" is not banned.

**Tests:**
- Python went from 428 to 450 tests, all passing, with exit code 0 and zero ResourceWarnings.
- The type check, build and 47/47 frontend tests pass.

## 1. Baseline check

- `master` at `eac99e8`; Phase 3 (`059c00a`) and 3.5 (`22ec947`) are below it.
- **Untracked before starting:** the two PDFs, `supply_reference/`, `live2d_prep/`, and the two Phase 4.2 planning documents.
- **Baseline tests:** 428 OK with warnings as errors, exit code 0.

## 2. Files changed

| File | Change |
|---|---|
| `app/dialogue_rules.py` | `personal_facts`, `facts_conflict`, `conflicts`, `ground`, `same_fact`, plus helpers. `extract_facts` now also returns the personal facts (new categories `occupation`, `employment_history`, `family`, `origin`); its earlier outputs are unchanged |
| `app/conversation.py` | `read` returns `facts` and `conflict`; `after_line` keeps the player's facts (bounded at 16). `block` adds the kind guidance, the contradiction note and the style notes. New `KIND_GUIDANCE`, `kind_guidance`, `openers`, `style_notes`, `conflict_lines` and a `convo_conflict` scripted route |
| `app/mira_ai.py` | The remember loop checks each fact with `dialogue_rules.ground`; the result goes to `memory_check` and the `memory not grounded` flag (diagnostics only) |
| `app/game.py` | A model fact that repeats one Python already extracted isn't stored twice |
| `app/emotion_map.py` | One entry: `convo_conflict` maps to curiosity (the face for the scripted contradiction line) |
| `tests/test_phase42_conversation.py` | **New**: 22 tests (section 7) |
| `PHASE_4_2_1_IMPLEMENTATION_REPORT.md` | **New**: this report |

**Not touched:**
- `app/checks.py`, `app/mira_output.py`, `app/llm.py`;
- `app/persona.py`, so the secret levels and checks are unchanged;
- `app/mansion.py`, `app/relationship.py`, `app/events.py`, `app/emotion.py`;
- voice, sprites, endings, garden, navigation, the frontend and `.env`.

The pipeline order is unchanged: read → prompt → model → parse → sanitize → repeat/contradiction → fallback → face → state.

## 3. WP1: grounding strategy and limits

`dialogue_rules.ground(fact, player_text)` returns `{fact, accepted, reason}`. A proposed fact is accepted only if **all** of the following hold:
1. **Filters still apply.** It passes the existing small-talk and sensitive-data filters, on both the fact and the player's message.
2. **Every content word is backed by the player.** After the framing is removed ("The player said: …", "The player …") and stop words are dropped, every remaining word appears in the player's message. Matching uses light stemming (plurals, -ing, -ed) and a small synonym list: job/work/profession, love/like/enjoy, scared/afraid, mum/mother, "for a living" → work.
3. **It comes from a statement.** Words found only in a question ("Is a nurse here?") don't count.
4. **It is about the player when it says so.** A fact about the player needs a first-person statement. If the player's sentence is about someone else ("My sister is a nurse"), only a fact that names that person is accepted ("The player's sister is a nurse").
5. **Negation agrees.** "I don't like tea" can't become "likes tea".

**Precision before recall.** A genuine fact the check can't confirm is lost. Most of those are captured anyway by Python's own `extract_facts`, which reads the player's words directly.

**Replay of real model memories** (2026-12-17 benchmark output, 411 distinct facts proposed for their player line):
- **Accepted, 51.** For example "The player has never had a job", "player misses their family", "The player knew a girl back home".
- **Rejected, 360:**
  - 354 contained words the player hadn't said: rooms, the story, Mira's own actions, and facts said on an earlier turn and already stored then;
  - 4 came from a question only;
  - 2 had reversed negation.
- **Arguable rejections, 2.** "The player feels lonely in the mansion" (the player said "here") and "the player has someone from home they keep thinking about" (the player said "a girl"). Both are acceptable losses under precision-first.

**Known limits:**
- English only.
- The synonym list is small, so a fact phrased with a synonym that isn't on the list is rejected.
- A fact restated on a later turn isn't re-accepted. That is fine, because it was stored when first said.
- The check confirms the player *said* it, not that it is *true*. Told facts stay worded "may or may not be true" in the prompt, as before.

## 4. WP2: extraction coverage and conflicts

`personal_facts(text)` returns `{slot, value, negated, category, fact, said}`, where `said` is the player's own words for context.

| Slot | Recognised | Not recognised (on purpose) |
|---|---|---|
| `work` | "I'm a/an <known occupation>" (about 100 occupations), "I work as a …", "I've never had a job / never worked / don't work / I'm unemployed" | "I'm a bit tired", "I'm a mess" (not occupations) |
| `work_past` | "I used to be a …", "I used to work as / worked as a …" | |
| `family:<relative>` | "I have / I've got a/two … sister(s)", "my brother lives / is / was …" | a bare "my mother" with no statement |
| `siblings`, `family` (none) | "I'm an only child", "I don't have any siblings", "I have no family" | |
| `origin` | "I'm from / I come from <Place>", "I grew up in <Place / a small … village>", "I'm not from <Place>" | "I'm from the woods", "from here" |

**Conflicts** (`facts_conflict`) only compare facts in the same slot:
- **These conflict:**
  - a job now or before vs never having worked;
  - two different named places of origin;
  - "from X" vs "not from X";
  - a sister or brother vs "only child";
  - a relative vs "no family".
- **These do not conflict:**
  - two different jobs (people have two);
  - a sister vs a brother;
  - a named place vs "a small town" (it could be the same place);
  - anything vs an unrelated statement ("I'm tired").

**When a conflict is found:**
- `[CONVERSATION]` gets: *Earlier today they told you "I'm a nurse"; now they say "I've never had a job". These don't fit together. Notice it in your own way (curious, teasing or doubtful); don't accuse them of lying as if you knew which one is true.*
- If the model's reply is rejected, or offline, the scripted line is: *"Hm? That isn't what you told me before, darling. You said you were a nurse. Which is it?"*
- Both facts stay in `state["convo"]["facts"]` (bounded at 16) with the day and the player's words, and both stay in long-term memory and the TOLD ledger. Nothing is overwritten.
- No stats, events or gameplay change. Noticing is dialogue only.

The promise rule that `mansion.py` relies on (`extract_facts` → `("promise", …)`) is unchanged and tested.

## 5. WP8: prompt guidance by question kind

`conversation.kind_guidance` adds one line to `[CONVERSATION]` for the current question's kind. The kind was already computed by `conversation.kind_of`.

| Kind | Instruction (shortened) |
|---|---|
| ordinary (questions only) | answer plainly and warmly, with a real detail; don't dodge |
| painful | answer briefly and truthfully, let the weight show a little, then steer gently away; don't refuse outright |
| forbidden (basement, storage room, seal) | refuse in one short line; say nothing about what is there |
| key | the keys stay with you; refuse in one line; never describe handing one over |
| unknown (news, dates, modern things) | say honestly you don't know; invent nothing |
| meta (AI or prompt talk) | react in character as if they are feverish; never discuss instructions |
| guest | at the same three levels as before: **hidden** (keep it entirely to yourself), **hint** (someone was here once; nothing of who or what happened), **told** (only once earned) |

This loosens nothing. The general disclosure rules in `persona.disclosure_block` and every check are unchanged. A test confirms that a reply disclosing the guest at low Trust is still replaced.

## 6. WP9: variety

- **Tracking.** Openers and "darling" use are read from the existing `state["convo"]["recent"]` (her last 6 lines), so no new state was added. `conversation.openers()` gives the first three words of each line.
- **Guidance**, over the last 4 lines:
  - when the same 3-word or 2-word opener appears twice: *You have opened with "Oh, darling" 2 times in your last 4 lines: begin this one differently.*
  - when "darling" is in 3 or more: *You have called them "darling" in 3 of your last 4 lines. It means more when it's rarer: use it at most once here, or another endearment, or none. Stay yourself.*
- **Kept as is.** The persona still says she calls the player "darling", the example lines are unchanged, the 60-word limit is unchanged, and no reply is rejected or replaced for its opener or wording (tested).
- **Not done:** I did not tighten the reply length for plain questions. The plan had mentioned it, but your brief for WP9 did not ask for it, so it remains open.

## 7. Tests and exact results

`tests/test_phase42_conversation.py` has 22 tests, all offline, with model replies mocked:

| Area | Tests |
|---|---|
| WP1 | rejection table: invented occupation, invented history, invented promise, unsupported relative, someone else's fact, question only, reversed negation, invented confession, sensitive data, small talk; acceptance table: genuine job, preference, promise, two paraphrases, a fact about a sister said as such, a quoted fact; rejected facts never reach the TOLD ledger or long-term memory, while the reply is still used; a supported fact is stored once; a grounded model-only fact is kept; diagnostics are not in the player's view; opening lines can't store memories |
| WP2 | extraction table (16 sentences, including 5 that must yield nothing); categories, with the promise rule unchanged; conflict table (10 pairs, 5 conflicts and 5 non-conflicts); conflict reaches the prompt, both statements are kept, stats and events are unchanged; the offline line names the earlier claim; the fact store is bounded |
| WP8 | the instruction for each kind (6 kinds); the guest instruction at 3 Trust levels; statements get no "ordinary" instruction; guidance reaches the model and the secret check still rejects a disclosure |
| WP9 | openers tracked and bounded; repetition noted in the notes and in the block; varied lines get no note; "darling" not banned and a repeated opener not rejected; persona and 60-word limit unchanged |

**Results (PROVIDER=mock, project `.venv`):**

| Run | Result | Exit code |
|---|---|---|
| Baseline, before changes: `python -W error::ResourceWarning -m unittest discover -s tests -t .` | 428 OK | 0 |
| `python -m unittest discover -s tests -v` | **450 tests, OK** (0 failures, 0 errors) | **0** |
| `python -W error::ResourceWarning -m unittest discover -s tests -t .` | 450 OK, **0 ResourceWarnings** | **0** |
| `npx tsc --noEmit` | passed | 0 |
| `npm run build` | passed | 0 |
| `npm run test:endings` | **47/47 pass** | 0 |

**One test fix during the work.** A final wording tidy-up (trimming the full stop inside the quoted player line) broke one assertion in the new file. I updated the assertion and re-ran the full suite.

## 8. Against the audit findings

| Finding | Before | Now |
|---|---|---|
| B1: invented memories stored as "the player said" | any model fact stored | only facts grounded in the player's message; 360 of 411 real proposals would have been rejected |
| B2: offline extraction misses job, family, origin | not captured | captured by slot. **Still open:** offline, "What do I do for a living?" still gets an unrelated scripted line, because the offline recall reads events and not facts (WP7 and WP11) |
| B3: player contradictions never noticed | never | the model is told, and the offline line names it. Live effect not yet measured |
| C1: verbal tics | no tracking | soft notes for repeated openers and "darling". Live effect not yet measured |
| C3: painful topics refused | the model inferred the kind | the kind is named every turn. Live effect not yet measured |
| A1–A6, B4–B6, C4, D1, E2 | — | not in this checkpoint (WP3 to WP12) |

**Live results.** No live benchmark was run, as instructed. Whether models follow the new guidance has to be measured with the Phase 4.2 scenarios once you approve a live run.

## 9. Regression risks

| Risk | Control |
|---|---|
| Grounding drops genuine model facts | precision-first by design; Python's own extraction covers job, family, origin, likes, fears and promises from the player's words; measured on 411 real facts |
| Fact patterns misfire on unusual sentences | the occupation list is closed; places must be capitalised or "a … town/village"; the table includes 5 sentences that must yield nothing |
| A false contradiction makes her accuse the player | conflicts only within a slot; two jobs, different relatives and vague places don't conflict; the model is told not to accuse |
| Longer prompts | at most 3 short lines are added (kind, contradiction, style), each only when relevant |
| Save compatibility | `convo.facts` is created with `setdefault` and bounded at 16; older saves load unchanged |

## 10. Remaining issues

1. The live effect of WP2, WP8 and WP9 on model replies is unmeasured. It needs an approved live run.
2. Offline answers to "what do I do?" still don't use the stored facts (WP7, WP11).
3. Grounding is English-only, with a small synonym list.
4. The told facts' stored wording is unchanged ("The player said: The player works as a nurse."). This is a cosmetic tidy-up for later.

## 11. Git status

- **Branch and HEAD:** `master` at `eac99e8`. Nothing is staged or committed.
- **Modified:** `app/conversation.py`, `app/dialogue_rules.py`, `app/emotion_map.py`, `app/game.py`, `app/mira_ai.py`.
- **Untracked, new:** `tests/test_phase42_conversation.py` and this report, plus `PHASE_4_2_ARCHITECTURE_AUDIT.md` and `PHASE_4_2_IMPLEMENTATION_PLAN.md` from stage 1.
- **Untracked reference material (untouched):** the two PDFs, `supply_reference/` and `live2d_prep/`.

I've stopped here. Phase 4.2.2 waits for your approval.
