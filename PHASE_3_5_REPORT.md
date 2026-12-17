# 7 Days, Phase 3.5 report: AI intelligence, emotional expression and world integration

Nothing is committed or pushed. The Phase 3 work (voice and expression refinement) is also still uncommitted; both phases are in the working tree together, ready for review.

## 1. Summary

- Mira now follows the conversation. A follow-up such as "What happened?" picks up the subject her last line introduced. "Really?" stays on the current subject. Answers to her questions are read as answers. She recalls events by day, avoids repeating herself, and asks for clarity when a message could mean anything.
- Her face, the words and her inner feeling are decided together. She can hide jealousy or hurt behind a polite face. Everyday talk gets subtle faces instead of a blank one, positive emotions no longer share one face, and wary faces need a reason.
- The moon garden is a real place. You reach it through a door in the hallway. It has its own background, Mira's gardening poses, five things to examine, a buried clue, two garden-only choices, and her reactions.
- All 8 rooms, the locks, the presence rules and the six endings were re-checked by tests and in the browser. The bath and shower art are never shown.
- ElevenLabs was not modified. A regression against your configured voice passed.

## 2. Files

**Created**
- `app/conversation.py`: conversation thread, topic tracking, follow-up resolution, dialogue acts, repetition and contradiction checks, offline lines
- `tests/test_phase35_conversation.py` (19 tests), `tests/test_phase35_garden.py` (15), `tests/test_phase35_mansion.py` (7)
- `PHASE_3_5_REPORT.md` (this file)

**Modified**
- `app/mira_ai.py`: uses the conversation reading. It rejects replies that repeat a recent line or contradict the story. It accepts a plain-text reply when the model drops the JSON wrapper, and it no longer flags Mira echoing her own sample line as a "prompt leak".
- `app/persona.py`: a "who you are right now" line that changes with Trust, Suspicion, Obsession and her feelings
- `app/emotion_map.py`: conversation emotions, concealment (masking), subtle everyday faces, more varied positive faces, the wary-face rule, the garden reaction
- `app/mansion.py`: the garden room, its hallway-only door, `reachable` in the room view, garden features and `examine()`, the rusted locket clue, two garden choices
- `app/game.py`, `app/main.py`: the `examine` action and `POST /api/game/{sid}/examine`
- `app/sprites.py`: the garden background is a room background, plus the "garden together" pose
- `app/events.py`, `app/emotion.py`, `app/relationship.py`, `app/recall.py`: garden memories, her reaction to the secret flower bed (Trust −1, Suspicion +4, once), and the garden recall topic
- `Mira_figma/src/App.tsx`, `api.ts`, `index.css`: a "Look closer" row on the map. Rooms reached only through the hallway are dimmed and marked "VIA HALLWAY". There is a "Look around" button, and "Go to Mira" only appears when one step gets you there.
- Tests updated, because the garden used to be "not a room": `test_art_integration.py` (one test, now "reached through the hallway") and `test_phase25.py` (one assertion). `test_phase3_expressions.py` gained 8 tests.

**Removed:** nothing.

**Untouched:** `app/voice.py`, `app/voice_presets.py`, `Mira_figma/src/voice.ts` and the voice controls. Endings, ending conditions and ending art are also unchanged.

## 3. How context works

Each message is read by Python (`conversation.read`) before the model sees it:

- **Dialogue act:** greeting, farewell, joke, feeling, question, statement, or answer. It is an answer only when her last line ended in a question.
- **Subject:** taken from the message's own words. A follow-up with no subject of its own takes the new subject her last line introduced ("Because the outside world is dangerous" → "What happened?" → outside). "Really?" and "Go on" stay on the subject she is still on.
- **Ambiguity:** "What about it?" with nothing to refer to asks for clarity.
- **Short-term thread:** the last 6 exchanges, the current subject and its age, and up to 2 claims per subject. It has a fixed size, so it never grows.
- **Long-term memory:** existing memories and events are searched with the inherited subject, so "What happened?" recalls the right things. "Yesterday" recalls the day before.
- **Knowledge limits:** recall uses only what she witnessed or was told. Suspicions are never stated as fact, and secrets stay gated by the relationship.
- **Repetition:** a reply that nearly repeats a recent line is replaced. When a subject is used up offline, she says so instead of looping.
- **Contradiction:** canon facts (where she found you, that she lives alone, that the ultimatum holds, that the garden exists) are checked, and a contradicting reply is replaced.

All of this goes into a `[CONVERSATION]` block in the prompt. Python still decides every stat, event, room and ending. The reading itself changes no game state, and a test checks this.

**Live check with your OpenAI model:** 8 turns, all model replies. Follow-ups stayed on topic. "What did I just tell you I do?" got "you're a nurse". Asked about the locks again later, she recalled what she had said. Before two fixes in this phase, 4 of 7 replies in the same test were thrown away (a sample-line false positive, and a reply without JSON).

## 4. Emotion system

There are three layers:
- **Feeling:** her inner state, from `emotion.py`.
- **Label:** the emotion of the line, one of 28 GoEmotions labels plus suspicion.
- **Face:** one of the 29 expressions.

`emotion_map.decide` reconciles them:
- Her words win over a model label that contradicts them.
- Strong reactions linger over idle lines and then fade.
- Horror faces need a justified moment.
- New: when she feels jealous, frustrated or afraid of being left but says something sweet, the face is restrained (neutral, shy or nervous) and the line is marked `masked`.
- New: ordinary talk with good affection shows shy or curious instead of blank neutral.
- New: admiration, gratitude and love have their own faces (blushing, happy, longing).
- New: suspicious, angry and pouting faces need her words, Suspicion of 50 or more, or a betrayal.
- Activity poses are kept while she speaks, as in Phase 3.

Over 75 offline lines, 11 different faces appeared, and neutral was used only 3 times. All 29 faces were captured in the dev preview, each loading as a single sprite.

## 5. Garden

- **Navigation:** Hallway ↔ Moon Garden only. From the garden you can only go back to the hallway. It is not an exit: escape still needs the foyer gate.
- **Schedule:** she gardens on peaceful afternoons, as before. You can still see her from the hallway window, and now you can walk out and talk to her. I tried an extra "every other afternoon" slot, but it shifted the balance tests (devotion pacing, escape recovery), so I took it out.
- **Interactions, each taking time:**
  - black roses
  - moon flowers: the ringed bed with newer soil, which she reacts to if she sees you looking
  - stone fountain: the carved line "Seven days to be loved. Forever to be kept."
  - iron bench: a tally of seven marks
  - garden walls
- **Search:** finds the Rusted Locket, with the man from the portrait and "E. Day VII". It is a clue only and opens nothing.
- **With Mira there:** "Kneel beside her and help with the roses" (remembered as "tended the roses"), and "Did you plant all of this yourself?". Free text about the garden works too.
- **Story:** all of it fits the existing story (the last guest, the seventh night, her mother's garden). No new storyline.
- **Old saves:** saves without a garden still load, and the garden fills in on first search.

## 6. Six endings

| Ending | Trigger (unchanged) | Browser: lead-in → final | Reload | Reduced motion | Exit → menu, Continue disabled |
|---|---|---|---|---|---|
| Shattered Trust | Trust reaches 0 | ✓ | final screen restored | ✓ no shake or flash | ✓ |
| Seventh Midnight | Day 7 ends without devotion | ✓ | ✓ | ✓ | ✓ |
| Never Leave | asks to leave, Obsession ≥ 70 | ✓ | ✓ | ✓ | ✓ |
| The Last Goodbye | asks to leave, Obsession < 70 | ✓ | ✓ | ✓ | ✓ |
| Forever, Together | stays after passing | ✓ | ✓ | ✓ | ✓ |
| The Open Gate | escape succeeds | ✓ (no lead-in, by design) | ✓ | ✓ | ✓ |

A new test also checks that a recorded ending can't be replaced, and that no moves or examines work afterwards.

## 7. Test results

- Python: **353 tests, all pass** (`-W error::ResourceWarning`, mock provider). Phase 3.5 added 49.
- Frontend: `tsc --noEmit` OK, `npm run build` OK, `npm run test:endings` **47/47**.
- The dev preview is not in `dist`, and there are no API keys in `src` or `dist`.

## 8. Browser results (headless Chrome, real browser)

- **Garden walk-through:** hallway (Mira seen through the window) → "Go to Mira" → garden background with her gardening pose → help with the roses (kneeling pose) → Look around → moon flowers. She reacts with a nervous face, and the stat change shows. After a reload, the scene is restored. It also checked out at phone width (390 px).
- **All six endings:** see the table above.
- **Voice (real ElevenLabs, your configured voice):** status was available. A line was spoken: 200, about 288 KB MP3. Replay came from the cache, byte-identical. A stale line id was refused with 409. In the browser, Replay, Skip and Mute were shown and the speak requests fired. This used a few short lines of your credits.
- **Real OpenAI conversation:** see section 3.

## 9. Remaining issues

Fixed after review:
- **Mood hint:** the hint now follows the face she is showing. After her nervous reaction at the flower bed it reads "Her smile has gone thin and careful.", not "She is humming to herself."
- **Deflection:** the prompt now tells her how to treat four kinds of question:
  - ordinary questions get a plain answer;
  - things she doesn't know, she admits;
  - painful subjects get a brief, truthful answer;
  - forbidden ones get a single clear refusal.

  Secrets near her Trust threshold may be hinted at but not told. In a live check she answered the questions about her book, her tea and her day plainly. She said she doesn't know the date outside, answered about her mother briefly, refused to discuss the basement, and only hinted that someone was here before you.

Still open:
- On the main menu at 1366×768, the portrait art ends in a hard edge. This was there before this phase and is not changed by it.
- Offline (mock) lines per subject are limited (2–3). When they run out, she says she has told you all she will. With the real model this doesn't come up.
- When she talks about something painful, the live model sometimes picks a curious face rather than a sad one.

## 10. Commits

Phase 3 and Phase 3.5 are two separate local commits. Nothing is pushed.
