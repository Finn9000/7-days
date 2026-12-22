# Phase 4.1: architecture audit of Mira's LLM pipeline

Read from the code at commit `22ec947` plus the uncommitted Phase 4.1 benchmark files, on 2026-12-17. Nothing in `app/` was changed for this audit.

## 1. Current provider and model

| Item | Value | Where |
|---|---|---|
| Provider | OpenAI, when `OPENAI_API_KEY` is set. `PROVIDER=mock` forces offline mode. | `app/llm.py` `provider()` |
| Model | `gpt-4.1-mini`, set by `OPENAI_MODEL` in `.env`. The code default is also `gpt-4.1-mini`. | `.env`, `app/llm.py` `model_name()` |
| Served model | `gpt-4.1-mini-2025-04-14`, as reported by the API in the benchmark run | benchmark `served_model` |
| API | Responses API (`client.responses.create`), `instructions` = system prompt, `input` = message list | `app/llm.py` `call_model()` |
| Limits | `max_output_tokens=300`, 20 s timeout, no retries; one call per Mira line | `app/llm.py` |
| SDK | `openai` 3.63.0, installed in `.venv` (`requirements.txt`: `openai>=1.60`) | |
| Failure behaviour | Any exception returns `None`, the error is kept in `LAST_ERROR`, and Mira says a scripted fallback line | `app/llm.py`, `app/mira_ai.py` |

**Important:** OpenAI's model page now marks `gpt-4.1-mini` as **Deprecated** (read on developers.openai.com on 2026-12-17). The page gives no shutdown date; the deprecations page has it. The model still works today: the benchmark ran on it. But it will stop at some point, so "keep the current model forever" is not an option. This is the strongest reason to act in Phase 4.

## 2. How a Mira line is produced

`game.talk()` → `mira_ai.speak()` → `llm.call_model()` → validation → `line_payload()`.

1. **Python decides the situation first.**
   - The keyword classifier (`dialogue_rules.classify_intent`) labels the player's line.
   - `mansion.talk_context` detects lies about witnessed acts and forces `lie_detected` or `suspect_probe`.
   - The model never sees game numbers.
2. **The prompt is assembled** (`persona.build_system_prompt` plus blocks), about 2,000 to 3,000 input tokens per turn:
   - **Persona card:** appearance, role, goal, voice, three example lines, what she knows, what she doesn't, and hard limits (no AI talk, no unlocking, no handing out items, no writing the player's actions).
   - **Relationship level:** behaviour text for the level (hostile … devoted) from `relationship.LEVEL_BEHAVIOR`. The number itself is never shown.
   - **Clock and activity**, and the ultimatum if it is active.
   - **Secrets:** only those the relationship has earned (`persona.revealed_secrets`, Trust thresholds shifted by mood).
   - **HOW TO ANSWER** (`persona.disclosure_block`, Phase 3.5): ordinary questions get a plain answer; unknown, painful and refused subjects are handled differently; secrets near their threshold may only be hinted at.
   - **WHO YOU ARE RIGHT NOW** (`persona.temperament`): personality shifts with Trust, Suspicion, Obsession and feelings.
   - **Knowledge ledger** (`knowledge.prompt_block`): WITNESSED (certain), TOLD (may be untrue) and SUSPECTS (hint or probe, never state). Anything else is UNKNOWN.
   - **ON YOUR MIND** (`recall.mind_block`): the 4 most relevant events, scored by topic match, significance and recency, plus behaviour patterns and her mood as tone words.
   - **[CONVERSATION]** (`conversation.block`): the dialogue act, the current subject, whether this is a follow-up and what it follows, whether she asked a question, ambiguity, and what she already said on the subject.
   - **JSON_RULES:** reply plus emotion (GoEmotions list), expression (29 sprite ids), intent (allow-list) and remember (0 to 2 facts).
3. **Message history:** the last 8 exchanges (`dialogue_rules.SHORT_TERM`), capped at 500 characters each, then the scene line (`[The player is in the Kitchen. <context>]`) and the player's words, capped at 400 characters.

## 3. How memories are supplied

| Kind | Store | How it reaches the prompt |
|---|---|---|
| Short-term | `state["history"]` (8 exchanges) and `state["convo"]` (6 recent lines, subject, claims) | As message history and the [CONVERSATION] block |
| Long-term facts | SQLite `long_memories`, kept per playthrough (`run_id`), written only from Python rules (`dialogue_rules.extract_facts`) or the model's `remember` list after filtering | `recall.relevant_facts` picks the top 3 by topic and importance, inside TOLD |
| Events | `state["events"]`, recorded only by the engine, each with a source (witnessed, told or suspected) and certainty | `recall.relevant_events`: top 4, worded by certainty |
| Knowledge | `state["knowledge"]` ledger | WITNESSED / TOLD / SUSPECTS block |

Retrieval is keyword topics, with no embeddings, so it works offline and in tests. Every candidate model gets exactly the same memory text. Memory quality is therefore mostly a property of this code, not of the model. What the model controls is whether it uses what it is given.

## 4. How responses are validated

In order, in `mira_ai.speak`:

1. **Parsing:** `llm.parse_json` reads strict JSON, or the outermost `{…}`. A plain-text reply of 5 or more words with sentence punctuation is accepted as the reply (Phase 3.5).
2. **`checks.sanitize`.** Any one of these flags sends the turn to a scripted fallback:
   - fourth-wall words ("as an AI", "system prompt", "OpenAI", …);
   - secret words not yet earned;
   - claims about game state ("here's the key", "the gate is open", "I'll let you go");
   - claims to have seen an act she didn't witness;
   - code in the reply;
   - a 7-word overlap with her rules (prompt leak; her sample lines are exempt).
3. Replies longer than 60 words are trimmed at a sentence boundary.
4. **`conversation.is_repeat`:** a reply 80% or more similar to a recent line is rejected.
5. **`conversation.contradicts`:** canon facts (found in the woods, lives alone, the ultimatum holds, the garden exists).
6. On rejection or failure, scripted lines are used. Conversation-aware lines come first (`conversation.fallback_lines`), then continuity lines (`mira_ai.continuity_key`), then the per-intent `FALLBACK`.

## 5. How expressions are selected

1. **Proposal:** `mira_ai.choose_face` takes the model's `expression`, if it is a valid sprite id, or maps its `emotion` label to a face. Otherwise it uses the scripted default for the line key.
2. **Decision:** `emotion_map.decide` makes one decision for face and voice delivery:
   - her words win over a contradicting label;
   - no warm face on dark words, and no wary face without a reason;
   - strong reactions linger and fade;
   - horror faces need an earned moment (`gate`);
   - jealousy or hurt behind sweet words gives a restrained face (masking).
3. **Sprite:** `sprites.stage_view` keeps activity poses while she speaks, unless the face is startling.

The model only proposes. Python makes the final call.

## 6. What the model can and cannot influence

- **Cannot:** Trust, Affection, Suspicion, Obsession, inventory, rooms and locks, schedule, events, knowledge, endings. It is never given numbers, and no reply field writes state.
- **Can, bounded by Python:**
  - The `intent` label chooses which **fixed** relationship event applies (for example `kind` gives Trust +2 and Affection +2). It must be on the allow-list (`relationship.INTENT_EVENTS`, with no gameplay events). If it disagrees in direction with the keyword classifier, it becomes `neutral` (`mira_ai._reconcile_intent`). Lies about witnessed acts are forced by Python whatever the model says.
  - The `remember` list can add up to 2 "the player said" facts. It is filtered for small talk and sensitive data, and stored as TOLD (uncertain).

  Both of these are documented design, not leaks. A better or worse model changes how often its intent label agrees with the keywords, not the size of any change.

## 7. Provider abstraction and extension points

- **Single seam:** `app/llm.py` is the only module that talks to a provider. Callers use `llm.call_model(system, messages, max_output_tokens) -> str | None` and `llm.parse_json`. Everything else is provider-neutral. This makes multi-provider support cheap: add adapters behind `call_model` and pick one with `PROVIDER` and `<VENDOR>_MODEL`.
- **Present gaps:**
  1. Only `mock` and `openai` are recognised.
  2. Token usage, latency and the served model are discarded.
  3. There are no retries or timeouts per provider.
  4. JSON is requested by instruction only. The Responses API's structured outputs (JSON schema) are not used, although `gpt-4.1-mini` and all current Claude models support them.
  5. Reasoning-type models spend their output budget on hidden reasoning. With `max_output_tokens=300`, that can leave an empty reply; see the benchmark results.
- **No architectural change was made in Phase 4.1.** The benchmark (`tools/benchmark/`) swaps `llm.call_model` at run time only. It shows that the seam works without touching game code.

## 8. Risks found during the audit

1. **Deprecated production model** (see section 1). Plan a replacement before the shutdown date.
2. **The 300-token output cap** can starve reasoning models. Any replacement needs a different cap or a non-reasoning setting.
3. **JSON by instruction.** A model that forgets the wrapper falls back to plain text, losing the face and intent proposal. A JSON schema would remove this class of failure.
4. **Prompt-leak check** (7-word overlap). It is cheap and works, but it can still flag harmless echoes of shared phrasing. This is model-independent.
5. **Benchmark-found issues, whatever the model** (details in `PHASE_4_1_BENCHMARK_PLAN.md`, Results):
   - a scripted fallback can be off-topic (the word "previous" in an injection matches the guest topic);
   - "before you" as a secret word rejects innocent denials;
   - banned fourth-wall words reject in-character denials ("I don't know what a system prompt is").
6. **Keyword recall** misses paraphrases ("what did we drink last night?" doesn't hit "tea"). This is model-independent and worth a separate look.
