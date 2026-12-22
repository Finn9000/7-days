# Phase 4.2 architecture audit: conversational depth

Date: 2026-12-22. Baseline: `master` at `eac99e8` ("feat: complete Phase 4.1 LLM reliability and benchmarking"). The working tree is clean apart from four untracked reference items (the two PDFs, `supply_reference/` and `live2d_prep/`). The production model is `gpt-4.1-mini`.

This audit made no code changes. Its evidence comes from three sources:
1. **The code**, read file by file.
2. **Offline probes**: about 19 player lines run through the real game with the mock provider, using the scripted path.
3. **Saved live replies**: 308 accepted model replies from the 2026-12-17 benchmark runs (gpt-4.1-mini and gpt-5.4-mini, in `.cache/benchmark/phase412-*`).

**No new paid calls were made.** Live findings are therefore limited to the 19 existing scenarios.

## 1. How a conversation turn works today

```
player text
  -> game.talk                     (cleans the text, keyword intent, forced events such as a lie probe)
  -> mira_ai.speak
       conversation.read            act, kind, topic, follow-up, ambiguity, recall: deterministic regex
       recall.relevant_facts        up to 3 long-term facts sharing a keyword topic, plus pinned identity/promises
       recall.mind_block            up to 4 events (topic, day or significance), habits, mood tone
       conversation.block           [CONVERSATION]: act, follow-up target, subject, what she said on it, last lines
       persona.build_system_prompt  card, level behaviour, disclosure rules, temperament, WITNESSED/TOLD/SUSPECTS
       llm.call_model               system + JSON rules, last 8 exchanges of history, scene + player line
       mira_output.read             field-by-field parse and recovery (Phase 4.1.2)
       checks.sanitize (+ leftover) fourth wall, prompt leak, sight claims, game-state claims, secrets by level
       repeat / contradiction       word-overlap (Jaccard >= 0.8) against the last 6 lines; 6 canon regexes
       fallback                     conversation.fallback_key -> scripted line by question kind / topic / act
       emotion_map.decide           face and voice from the label, her mood and recent history
       conversation.after_line      updates the thread: topic, last 6 lines, 2 claims per topic
  -> game.talk                     intent reconciled -> mansion.apply_talk (Python stats)
                                   facts: dialogue_rules.extract_facts(player text) + the model's "remember" list
```

**Strengths to keep:**
- **One deterministic reading of every message** (`conversation.read`) feeds both the model prompt and the offline fallback, so mock mode and tests exercise the same understanding.
- **Python owns all state.** The model's output can only:
  - propose words;
  - propose a face, from a list;
  - propose an intent, which Python reconciles with keywords and which only selects a fixed relationship event;
  - propose up to two facts to remember.

  Nothing else in its output reaches game state.
- **Disclosure is controlled in layers:**
  - secrets are placed in the prompt only when earned;
  - a hint is allowed within 15 Trust;
  - `persona.secret_leaks` checks what a reply discloses at each level;
  - scripted fallbacks follow the same three levels.
- **Knowledge has certainty** (witnessed, told, suspected), both in the events and in the ledger. The prompt words each item by its certainty.
- **Recall is scoped:** by topic, by day ("yesterday"), with paraphrase aliases, and never across playthroughs.
- **Bounded prompt and state:**
  - a fixed 8-exchange window;
  - a small `state["convo"]` thread (6 lines, 2 claims per topic, 12 topics);
  - capped facts and events.

**Testing today:** 428 Python tests, and a benchmark harness that keeps accepted model replies separate from fallbacks.

## 2. Findings by area

Each finding is marked:
- **[code]**: read in the code;
- **[offline]**: reproduced with the mock provider;
- **[live]**: seen in saved model replies.

### A. Conversational understanding

| # | Finding | Evidence |
|---|---|---|
| A1 | **Pronouns resolve to the subject of her last line, not to the thing named.** "Tell me about the portrait." → "Who painted it?" is read as the *guest* topic, because her line mentioned a guest. "Was he happy here?" is read the same way. The reader has no list of things mentioned; it only knows one open topic and the topics in her last line. | [offline] probe B; [code] `conversation.read` uses `last_topics` / `open_topic` only |
| A2 | **The model sometimes ignores the follow-up hint.** "Why do you keep this mansion locked?" → "What happened?": the model answered about finding the player in the woods. The `[CONVERSATION]` block did say the message follows up on her locks line. | [live] `follow_up`, gpt-4.1-mini |
| A3 | **Short follow-ups are one undifferentiated class.** "Really?" (doubt), "Why?" (reason), "How so?" (mechanism), "Tell me more" (elaborate) and "Go on" all become `followup = last line`. The prompt cannot tell the model which kind of continuation is wanted. Offline, the same per-topic list serves all of them, and after 2 to 3 turns it runs out ("I've told you all I'm going to about that"). | [code]; [offline] probe A |
| A4 | **Multi-part questions keep one part.** "Why are the doors locked and what's in the basement?" → one topic (locks) and one kind (forbidden). The offline reply only refuses the basement, and the prompt never tells the model there were two questions. | [offline] probe D; [code] `_main_topic`, `kind_of` return the first match |
| A5 | **Returning to a topic depends on the 8-exchange window.** `state["convo"]` holds a single open topic (it lapses after 4 exchanges) and 2 claims per topic. "Back to the garden…" works when the word "garden" is said again. "Back to what you said earlier" has no topic stack to return to. | [code] |
| A6 | **Ambiguity is detected only when no topic is open.** "What about that thing?" with the mansion topic open is read as being about the mansion; it should ask what they mean. | [offline] probe D |
| A7 | **Understanding is regex-based and English-only.** This is deliberate (offline, deterministic, no embeddings). It means coverage grows by adding patterns and test cases, and the plan keeps it that way. | [code] |

### B. Context retention

| # | Finding | Evidence |
|---|---|---|
| B1 | **Model-proposed memories are not checked against what the player said.** A model reply to "Good evening, Mira. The fire is nice." carrying `remember: ["The player admitted stealing the gate key.", "The player is a doctor."]` stores both facts: in the TOLD ledger (sent to every later prompt) and in long-term memory, as "The player said: …". This lets the model invent memories, which breaks a stated principle. It changes no stats today. | [offline] mocked reply, reproduced |
| B2 | **Offline fact extraction misses ordinary self-descriptions.** `extract_facts` catches names, promises, likes, dislikes, fears and "remember…". It misses "I'm a nurse", "I work as…", "I have a sister" and "I'm from…". So without a model, "What do I do for a living?" can't be answered, and "Do you remember what I told you about my job?" gets "I don't remember". | [offline] probe E; [code] `dialogue_rules.extract_facts` |
| B3 | **Contradictory facts are never compared.** "I'm a nurse" followed later by "I've never had a job" is not noticed. The benchmark's `contradiction` scenario fails its "notices the contradiction" check 11 times across the three 2026-12-17 runs, the most-failed check. Canon contradictions (her own story) are caught; the player's are not. | [live] `contradiction`; [code] `conversation.contradicts` covers canon only |
| B4 | **Recall can embellish.** "Do you remember what we did yesterday evening?" → "We shared tea… your hands trembling slightly as you sipped." The tea is a real event; the trembling hands are invented. The prompt says "say so rather than inventing it", but nothing measures or limits added detail. | [live] `previous_day` |
| B5 | **She doesn't track what she has asked.** `convo.said` keeps her lines per topic, but not the questions she asked or the player's answers. Nothing stops her asking again about something already answered. 67% of gpt-4.1-mini replies contain a question, so this matters. | [code]; [live] question rate |
| B6 | **Fact retrieval is keyword overlap with a cap of 3.** It works for listed topics (work, tea and so on). A fact whose words match no topic is reachable only through the 8-exchange history. | [code] `recall.relevant_facts` |
| B7 | **Certainty is kept well.** Witnessed, told and suspected stay separate in the prompt, and the scripted recall uses only witnessed or told events. No live reply in the saved runs claimed to have seen something it only suspects (the `checks` sight rule). | [code]; [live] |

### C. Personality consistency

| # | Finding | Evidence |
|---|---|---|
| C1 | **Verbal tics.** gpt-4.1-mini starts 28% of its replies with "Oh, darling" (44 of 155), says "darling" in 91%, and "curious" in 15% ("How curious, darling"). gpt-5.4-mini says "darling" in 99% of replies. The repeat check only catches near-identical whole lines (word overlap ≥ 0.8), so a repeated opener always passes. | [live] |
| C2 | **No assistant-speak found**, such as "feel free", "let me know" or "as an AI": 0 of 308 replies. The persona holds. | [live] |
| C3 | **Painful topics: gpt-5.4-mini refuses where the rules say answer briefly.** "Tell me about your mother." → "No, darling. I won't speak of her." The prompt gives four kinds of answer, but the turn's own kind (`reading.kind`) is used only by the fallback; the model isn't told which kind this question is. | [live] `mother`; [code] |
| C4 | **Jealousy doesn't show.** "I keep thinking about a girl I knew back home." → curious and teasing words, with a non-jealous face, 10 times across the three 2026-12-17 runs. Mentioning another person is not a jealousy trigger (`emotion.py` raises jealousy only on `rejected_affection`). The model's emotion label decides the face. | [live] `jealousy`; [code] |
| C5 | **Temperament changes by stats as designed.** Low trust makes her cold, high suspicion makes her probing, high obsession makes her clingy, and closeness makes her softer. This is sound and should stay the single source. | [code] `persona.temperament` |

### D. Dialogue quality

| # | Finding | Evidence |
|---|---|---|
| D1 | **Offline fallbacks ignore ordinary topics.** "Do you like tea?" gets "This is my home… I kept you." "What books do you read?" and "Do you cook often?" get "You ask so many questions…". The per-topic lines exist only for story subjects; tea, reading and cooking have none. This matters whenever the model is unavailable or its reply is rejected. | [offline] probe C |
| D2 | **Generic acknowledgement.** "I'm a nurse. I miss my patients." gets "Is that so? Tell me more, darling…" offline. The live model does acknowledge it ("Such a noble calling…"). | [offline] probe E; [live] |
| D3 | **Replies run long.** About 35 words average, with a 60-word cap. They are often two ideas plus a question, which makes the exchanges feel like isolated question-and-answer pairs. | [live] |
| D4 | **Fallback rate is low with a live model.** On 2026-12-17: gpt-4.1-mini 0 of 52 and gpt-5.4-mini 1 of 52 turns replaced. So the quality problems with a live model are mostly in what is accepted, not in what is rejected. | [live], Phase 4.1.2 report |

### E. Narrative integration

| # | Finding | Evidence |
|---|---|---|
| E1 | **Disclosure is solid.** The secret check catches early admissions at three levels; fallbacks follow the same levels. The Phase 4.1.2 QA added the "No, darling" correction. | [code]; tests |
| E2 | **Discovered clues are not offered to her.** The prompt is given events and patterns. Clues the player found (the portrait interest, the garden's `rusted_locket`) feed scripted lines (`portrait_again`), but the model is never told "they have found X" as something she might react to or deflect. Suspense comes only from the generic hint rule. | [code] |
| E3 | **Emotional reactions follow real events.** `emotion.react` is driven by recorded events, and `emotion_map.decide` reconciles the face with mood. The gap is that conversation content (C4) doesn't count as an event. | [code] |

### F. Frontend dialogue handling

- **No transcript.** The UI shows Mira's latest line, the narration and her memories panel. The player's own words are not echoed back, and there is no scroll-back. That fits the visual-novel style, but the player can't check what was said.
- **Input:** player input is capped at 400 characters, in both the UI and the backend.
- **Voice:** voice playback is tied to `line_id` and must not change.

## 3. What does not need changing

- The pipeline order: read → prompt → model → parse → sanitize → repeat/contradiction → fallback → face → state.
- The safety checks, secret levels, certainty ledger, structured output and recovery.
- Python-only stats, events and endings, and the keyword intent reconciliation.

## 4. Conclusion: incremental, not a refactor

The architecture is sound and already split along the right lines:
- understanding: `conversation.py`;
- memory: `recall.py`, `knowledge.py`, `memory.py`;
- persona: `persona.py`;
- validation: `checks.py`, `mira_output.py`.

Every weakness above can be fixed inside these modules, by giving Python's reading more structure and passing it to the model as short, specific instructions. One integrity fix (B1) should come first, because it touches a stated principle. Details are in `PHASE_4_2_IMPLEMENTATION_PLAN.md`.

## 5. Probe record (offline, mock provider, day 2 evening)

| Probe | Player lines | Reading problems | Reply problems (offline fallback) |
|---|---|---|---|
| A: short follow-ups after "Every lock in this house has a reason…" | Really? / Why? / How so? / Tell me more. | none (topic moved to "outside", which her line introduced) | "Tell me more" runs out after 3 turns |
| B: pronoun | the portrait → "Who painted it?" → "Was he happy here?" | 2 of 3: read as the guest topic | guest hint instead of an answer about the painting |
| C: topics and return | garden / tea / books / cooking / back to the garden | none | 3 of 5 off-topic (tea, books, cooking) |
| D: multi-part, ambiguous | locks + basement / "that thing" / "Is it true?" | 2 of 3: one part dropped; "that thing" not ambiguous | locks part unanswered |
| E: facts | nurse / lonely / "what do I do" / "remember my job" | none | job never stored offline; "I don't remember" |
