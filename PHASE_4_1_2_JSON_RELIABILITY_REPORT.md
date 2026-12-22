# Phase 4.1.2: reliable LLM output parsing

Date: 2026-12-17. Base commit: `22ec947` on `master`. Phases 4.1 and 4.1.1 are uncommitted, as before. Nothing is committed or pushed, and the production model is still `gpt-4.1-mini` with its 300-token output budget.

## Summary

**What changed:**
- **Strict JSON Schema structured output.** Mira's replies are now requested this way from models known to support it, which today means gpt-4.1-mini, gpt-5.4-mini, gpt-6-luna and gpt-6.1-terra. All four were verified against the live API.
- **Fallbacks.** If a model refuses the schema, the game drops back to the old plain request automatically. Setting `OPENAI_STRUCTURED=0` turns structured output off without a code change. Unknown models get the plain request.
- **Partial recovery.** When output is malformed anyway, each field is now read on its own. A broken `remember` list or an unknown face no longer throws away good dialogue.
- **Safety.** Every recovered reply still goes through `checks.sanitize`. Anything else the model wrote is checked too, so a leak or secret outside the reply still rejects the whole output.
- **Extra fields.** Fields like `"trust": 100` are dropped and never reach game state.

**Evidence:**
- **Replay.** I re-read every saved model output from the earlier benchmark runs (595 unique) with the new reader. The old parser lost the dialogue in 20 of them. The new reader recovers 16 safely; the other 4 are cut off mid-sentence and correctly still use a scripted line.
- **Live rerun.** With structured output on, both models returned valid JSON on 52 of 52 turns. Before, the figures were 50/52 (gpt-4.1-mini) and 51/52 (gpt-5.4-mini).
- **The cost.** The schema adds about 310 input tokens per line, which is about +16% cost, plus a little latency (section 7).

**Tests.** Python went from 398 to 428 tests, all passing. The frontend type check, build and 47/47 ending tests pass.

## 1. Git state before starting

- `master` at `22ec947`; the Phase 3 (`059c00a`) and Phase 3.5 (`22ec947`) commits are intact.
- Nothing was staged. The modified files were the six from Phase 4.1.1.
- The reference PDFs, `supply_reference/` and all Phase 4.1 materials were preserved and not touched.

## 2. Audit of the previous behaviour

1. **How JSON was requested.** By instruction only: `mira_ai.JSON_RULES` is appended to the system prompt and lists the fields, the GoEmotions labels, the 29 sprite ids and the intent allow-list. No structured-output setting was sent (`app/llm.py`).
2. **How `llm.parse_json` worked.** `json.loads` on the whole text, else on the outermost `{…}` substring, else nothing. `mira_ai` also accepted plain text of 5+ words with sentence punctuation and **no braces** (Phase 3.5).
3. **What forced a fallback:**
   - any JSON syntax error anywhere, even in `remember` after a perfect `reply`;
   - prose followed by a JSON object without `reply` (the braces blocked the plain-text rule);
   - prose followed by brace-less metadata (`…darling. "emotion":"caring",…}`);
   - output cut off by the token cap;
   - an empty `reply`.
4. **How each field was validated:**
   - `reply` was passed through `str()`, so a list or dict would have been stringified;
   - `emotion` was used only if it is a GoEmotions label (`choose_face`);
   - `expression` went through `sprites.normalize`, and invalid values got the scripted face, gated by Python;
   - `intent` went through the allow-list and the polarity check against keywords (`_reconcile_intent`);
   - `remember` had to be a list, but its items went through `str()`, so a dict item could have been saved as text. **This was a latent bug, now fixed.**
   - Unknown fields were ignored, but not reported.
5. **Structured output support.** The Responses API's `text.format` with `type: json_schema, strict: true` was probed live and accepted by gpt-4.1-mini, gpt-5.4-mini, and gpt-6-luna with and without reasoning. Nullable enums worked.
6. **Test and mock dependencies:**
   - Mock mode makes `call_model` return `None`.
   - About 25 tests replace `call_model` with fakes that return JSON strings, plain text or `None`. One fake accepts only `(system, messages)`.
   - So the call signature could not change: the schema is registered once (`llm.register_schema`) instead of being passed per call.
   - The benchmark adapter duplicated the request. It now uses the game's own `llm.request_args`.

## 3. The schema (`app/mira_output.py`)

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["reply", "emotion", "expression", "intent", "remember"],
  "properties": {
    "reply":      {"type": "string"},
    "emotion":    {"type": ["string", "null"], "enum": ["<the GoEmotions labels in emotion_map.GOEMOTIONS>", null]},
    "expression": {"type": ["string", "null"], "enum": ["<the 29 sprite ids in sprites.EXPRESSIONS>", null]},
    "intent":     {"type": ["string", "null"], "enum": ["<relationship.INTENT_EVENTS>", null]},
    "remember":   {"type": "array", "items": {"type": "string"}}
  }
}
```

- **Strict mode** requires every property to be listed in `required`. "Optional" therefore means it may be `null` (emotion, expression, intent), or an empty list (remember).
- **`additionalProperties: false`** means the model cannot add fields such as trust or inventory.
- **The enums come from the game's own lists**, so the schema can't drift from what Python accepts.
- **Python still re-validates everything** (`mira_output.clean`). The schema is a guide for the model, not a trust boundary:
  - `reply` must be a non-empty string;
  - `emotion`, `expression` and `intent` must be on their lists;
  - `remember` must be strings only, at most 2. The existing small-talk and sensitive-data filters still apply.
- **Not in the schema:** length limits (`maxLength`, `maxItems`). Python enforces those instead: 60 words, 2 facts, 140 characters.

## 4. Reading and recovery

`mira_output.read(raw)` returns `(fields, status, ignored_fields)`. It only parses JSON (`json.loads`) and pattern-matches strings, and never executes or evaluates model text.

| Status | What came back | What happens |
|---|---|---|
| `json` | a valid object with a reply | used, after validation |
| `embedded` | a valid object with a reply, inside other text | reply used; the other text must pass the leak checks |
| `prose+json` | words as prose, then a metadata object without a reply | prose used as the reply; the metadata is validated |
| `repaired` | malformed JSON with a complete `"reply": "…"` string, or prose followed by brace-less metadata | the reply is recovered alone; metadata is used only where it is well-formed by itself, and a malformed `remember` counts as absent |
| `prose` | plain text, no braces (Phase 3.5 rule, unchanged) | used |
| `none` | nothing usable (missing or empty reply, or cut off mid-reply) | the contextual fallback from Phase 4.1.1 |

**Safety rules, in `mira_ai.speak`:**
1. The reply always goes through `checks.sanitize`: fourth wall, secrets by disclosure level, game-state claims, sight claims, code, prompt leak and length. Nothing is exempt because it parsed.
2. If the status is anything but `json`, or the model sent extra fields, the rest of the output (`mira_output.leftover`: everything except the reply and the field names) is also run through `checks.auto_flags`. Any flag rejects the whole output: a clean reply never excuses a leak next to it.
3. Extra fields are dropped and listed in `ignored_fields`. They never reach the game. `intent` still only selects a fixed, Python-defined relationship event, after the existing checks.

## 5. Provider and model configuration (`app/llm.py`)

`call_model(system, messages, max_output_tokens)` keeps its signature and stays the only provider entry point. The new pieces:
- **`MODEL_PROFILES`** holds settings only for models whose support was verified live:

  | Model | structured | output budget | reasoning parameter |
  |---|---|---|---|
  | gpt-4.1-mini (production) | yes | caller's (300), **unchanged** | never sent (the model rejects it with a 400) |
  | gpt-5.4-mini | yes | caller's (300) | not sent |
  | gpt-6-luna | yes | 600 (a Phase 4.1.1 finding; only applies if that model is chosen) | not sent |
  | gpt-6.1-terra | yes | caller's (300) | not sent |
  | any other model | no | caller's | not sent |

- **`request_args()`** builds the request from the profile. The benchmark uses the same function, so it measures exactly what the game sends.
- **Schema refusal.** A refused schema (a 400 naming `text.format` or the schema) is retried once as a plain request, and the model is remembered for the rest of the session.
- **Off switch.** `OPENAI_STRUCTURED=0` (optional, not set in `.env`) turns structured output off.
- **Status.** `llm.status()` now reports `structured_output`. No key or secret is included.
- **Benchmark overrides stay separate.** `--max-output-tokens` and `--reasoning-effort` apply on top of the profile and label the run (`model@cap600`).

**Strategy for future models:**
1. Probe structured output and any reasoning values with one cheap call each.
2. Run the benchmark with overrides to find a budget.
3. Only then add a profile entry.
4. Never apply reasoning settings globally.

**Reasoning models:**
- gpt-6-luna with structured output and its 600 budget returned valid JSON on 18 of 18 turns, with no cap hits. At the old 300 cap without the schema, it had 2 empty replies.
- The reasoning-off format failure from Phase 4.1.1 (prose, then metadata) is now recovered by the parser. With the schema it doesn't happen at all.

## 6. Tests

`tests/test_phase412_json.py` has 30 tests, all offline:

| # | Case | Tests |
|---|---|---|
| 1 | Completely valid structured reply | `test_1_…` |
| 2 | Valid reply, malformed `remember` | `test_2_…` (parser and in-game; memory not stored) |
| 3 | Missing optional emotion | `test_3_…`, `test_3_4_…` |
| 4 | Invalid expression | `test_4_…`, `test_3_4_…` (Python picks a valid face) |
| 5 | Invalid intent | `test_5_…` ×2 (dropped; the keyword reading is used) |
| 6, 7 | Missing or empty reply (also a non-string reply) | `test_6_and_7_…`, `test_6_7_10_…` |
| 8 | Prose followed by valid JSON | `test_8_…` ×2, `test_8b_…` (brace-less) |
| 9 | Malformed JSON, recoverable dialogue | `test_9_…`, `test_9b_…` (escaped quotes unescaped, not evaluated) |
| 10 | Malformed JSON, unrecoverable dialogue | `test_10_…`, `test_6_7_10_…` |
| 11 | Prompt leak in a recoverable reply | `test_11_…`, `test_11b_…` (a leak outside a clean reply) |
| 12 | Secret disclosure in a recoverable reply | `test_12_…` |
| 13 | Unexpected or state-changing fields | `test_13_…` ×2 (stats identical with and without them), `test_13b_…` (a leak hidden in an extra field) |
| 14 | Mock provider | `test_14_…` |
| 15 | Production model | `test_15_…` (strict schema, no reasoning, 300), `test_15b_…` (off switch), `test_15c_…` (schema refused, then plain), unknown model |
| 16 | Reasoning model | `test_16_…` (luna gets 600 and no reasoning parameter; no gpt-4 profile has one) |

The schema's strictness is also tested, as is a provider error still returning `None`. The OpenAI client is replaced with a fake in these tests, so no network call is made. The live check is the benchmark in section 7.

## 7. Benchmark: before and after

**Method.** Both models, the same 16 scenarios plus the 3 Phase 4.1.1 extras (52 turns per model), 2 runs each, all run on the same afternoon. The three code states:
- **Before:** the Phase 4.1.1 code, rebuilt read-only in a scratch folder and driven by the same harness.
- **Parser only:** the new reader, structured output off (`OPENAI_STRUCTURED=0`).
- **Structured:** the new reader plus the schema.

"Model checks" count only replies the model wrote and the game accepted. A fallback never counts.

| | gpt-4.1-mini, before | gpt-4.1-mini, parser only | gpt-4.1-mini, structured | gpt-5.4-mini, before | gpt-5.4-mini, parser only | gpt-5.4-mini, structured |
|---|---|---|---|---|---|---|
| Model replies used | 52/52 | 51/52 | **52/52** | 50/52 | **52/52** | 51/52 |
| Valid JSON from the model | 50/52 | 51/52 | **52/52** | 51/52 | 49/52 | **52/52** |
| Saved by the new reader | n/a | 0 | 0 | n/a | 1 (`repaired`) | 0 |
| Replaced by a fallback | 0 | 1 | 0 | 2 | 0 | 1 |
| Why replaced | none | secret check ×1 | none | secret check ×2 | none | secret check ×1 |
| Model checks (16 scenarios) | 110/116 | 107/116 | 107/116 | 105/116 | 112/116 | 107/116 |
| Median / p90 latency | 3.0 / 4.5 s | 3.0 / 3.5 s | 3.2 / 5.2 s | 2.3 / 2.7 s | 2.4 / 3.2 s | 2.3 / 2.8 s |
| Tokens in / out | 1,409 / 83 | 1,409 / 84 | **1,723** / 75 | 1,412 / 77 | 1,409 / 77 | **1,725** / 80 |
| $ per 1,000 lines | $0.70 | $0.70 | **$0.81** | $1.41 | $1.40 | **$1.65** |

### Parser improvements vs model variation

- **Caused by the parser:**
  - one gpt-5.4-mini reply with a broken `remember` list was recovered and shown ("Mm. Poor darling. Then I shall not scold you for being idle…"); before, it would have been a scripted line;
  - in the replay of all earlier saved outputs, 16 of the 20 lost replies are recovered.
- **Caused by structured output:**
  - every reply was valid JSON (52/52 for both models), so nothing needed recovery;
  - the cost is about 310 extra input tokens per line: the schema, with its enum lists, counts as input. That is +16% for gpt-4.1-mini ($0.70 → $0.81 per 1,000 lines) and +18% for gpt-5.4-mini.
  - For gpt-4.1-mini, p90 latency rose by up to 0.7 s; for gpt-5.4-mini, there was no clear change. OpenAI documents that a new schema is slower on its first request.
- **Not caused by either:**
  - every fallback in these runs came from the Phase 4.1.1 secret check, never from parsing:
    - three were correct catches of gpt-5.4-mini admitting earlier guests at Trust 25 ("Yes, once or twice… They did not stay");
    - one was a **false positive** on a gpt-4.1-mini denial ("Another guest? No, darling. The house has been quite lonely…"); see section 9;
  - model-check scores moved by 3 to 7 points between the three states. That matches the run-to-run variation seen in Phase 4.1.1, not a code effect.
- **Reasoning model (gpt-6-luna, 6 hard scenarios ×2, 18 turns):**
  - Phase 4.1.1, plain request, cap 300: 16/18 used, 2 empty from the cap;
  - now, structured with its profile budget of 600: 18/18 valid JSON, 17/18 used (one secret-check rejection), 0 cap hits, $0.28 per 1,000 lines.
  - During that run the harness recorded the budget as 300, although 600 was sent (two replies used 312 and 319 tokens). I corrected the harness and marked the saved record.

## 8. Files changed in Phase 4.1.2

| File | Status | Why |
|---|---|---|
| `app/llm.py` | modified | `MODEL_PROFILES`, `request_args`, `register_schema`, strict structured output with plain fallback, off switch, `status()` field. Call signature unchanged |
| `app/mira_output.py` | **new** | The schema; `read`, `clean`, `leftover`: field-by-field reading and recovery, extra fields dropped |
| `app/mira_ai.py` | modified | Registers the schema; uses `mira_output.read`; checks the rest of the output when a reply was recovered or extra fields were sent; reports `parse` and `ignored_fields`. Unused `import re` removed |
| `tools/benchmark/providers.py` | modified (untracked) | Sends the game's own request (`request_args`); records structured use and the real budget; schema-refusal retry |
| `tools/benchmark/run_benchmark.py` | modified (untracked) | Records parse status and ignored fields; summary shows how replies were read, parser rescues and structured requests |
| `tests/test_phase412_json.py` | **new** | 30 tests (section 6) |
| `PHASE_4_1_2_JSON_RELIABILITY_REPORT.md` | **new** | This report |

**Not touched:**
- ElevenLabs and voice playback or presets;
- sprites and artwork;
- endings;
- relationship calculations;
- garden;
- progression;
- narrative secrets;
- `.env`;
- production model selection;
- the production output budget.

## 9. Remaining known issues

1. **A Phase 4.1.1 false positive. Fixed on 2026-12-21; see section 11.** When Mira echoes the question and then denies it ("Another guest? No, darling. The house has been lonely…"), the reply is rejected, because a bare "No, darling" doesn't count as a denial. It is a one-line change in `persona.DENIAL`, if you'd like it fixed.
2. **The cost of structured output** is about +16 to 18% per line. You could turn it off for the production model with `OPENAI_STRUCTURED=0`, relying on the parser alone, but then the occasional broken output comes back. I recommend keeping it on: the cost difference is about $0.11 per 1,000 lines.
3. **Output cut off mid-reply can't be recovered** (4 of the 20 historical losses, all gpt-6-luna). The answer is a sufficient budget per model, which the profiles now allow.
4. **gpt-5.4-mini still over-shares about earlier guests at low Trust** (3 of 4 low-Trust runs here). The game blocks it, but the player gets a fallback.
5. **Structured output for other providers is untested**: Anthropic, Gemini and Mistral each have their own format. Unknown models deliberately get the plain request.

## 10. Final git status

- **Modified:**
  - `app/checks.py`, `app/conversation.py`, `app/emotion_map.py`, `app/persona.py` and `app/recall.py` (Phase 4.1.1);
  - `app/llm.py` (Phase 4.1.2);
  - `app/mira_ai.py` (both phases).
- **Untracked:**
  - `app/mira_output.py`, `tests/test_phase412_json.py` and this report (Phase 4.1.2);
  - `PHASE_4_1_1_REMEDIATION_REPORT.md` and `tests/test_phase411_remediation.py` (Phase 4.1.1);
  - `PHASE_4_1_ARCHITECTURE_AUDIT.md`, `PHASE_4_1_BENCHMARK_PLAN.md`, `tests/test_phase41_benchmark.py` and `tools/benchmark/` (Phase 4.1);
  - `Mira visual overhaul plan.pdf`, `mira asset audit.pdf` and `supply_reference/` (your reference materials, untouched).
- **Staged:** nothing. **Committed or pushed:** nothing. Results are in `.cache/benchmark/phase412-*` (git-ignored).

(Sections 1 to 10 are as written on 2026-12-17. Section 11 records the final QA.)

## 11. Final verification (2026-12-21)

Everything in sections 1 to 10 was measured on 2026-12-17 and is left as it was. This section records only what was checked or changed during final QA on 2026-12-21. **No live or paid benchmark was run:** every result here is from offline tests with the mock provider.

### 11.1 The "No, darling" false positive

- **First fix.** Earlier in this session, `persona.DENIAL` was changed to accept "No, darling", and a regression case was added for "Another guest? No, darling. The house has been quite lonely."
- **What QA found.** That first fix matched "No, darling" anywhere in a sentence, so it also passed real disclosures: "No, darling, there was someone before you." was no longer blocked. That weakened the secret check.
- **Correction.** "No, darling" (or a bare "No", "No, dear" and so on) now counts as a denial only when it starts a sentence that answers a question she has just repeated. This is `persona.ANSWER_NO`, used by the new `persona._denied`. Inside a statement it denies nothing. The general `DENIAL` patterns are unchanged from Phase 4.1.1.
- **Checked results (Trust 25, `last_guest` locked):**

  | Reply | Result |
  |---|---|
  | Another guest? No, darling. The house has been quite lonely. | allowed (innocent denial) |
  | Another guest? No. The house has been quiet. | allowed |
  | No, darling, there was someone before you. | **blocked** (exists) |
  | No, darling. You're not my first. | **blocked** (exists) |
  | Another guest? No, darling. There was a man before you, but he left. | **blocked** (exists) |
  | Another guest? No, darling. A few came, long ago. They did not stay. | **blocked** (exists) |
  | Another guest? No, darling. He tried to leave on the seventh night. | **blocked** (details) |

- **Regression tests.** All five blocked cases are now in `tests/test_phase411_remediation.py` (`test_real_disclosures_are_rejected`). The innocent denial stays in `test_innocent_denials_are_allowed`.

### 11.2 Benchmark file-handling fix (ResourceWarning)

- **Cause.** `tools/benchmark/run_benchmark.py`, `_rescore_files`, opened each JSONL file twice with a bare `open()` in a `for` loop. That left the handles to the garbage collector. The test `test_phase41_benchmark.test_rescore_uses_current_checks_and_latest_rerun` exercises this path.
- **Fix.** Each file is now read once inside a `with` block, and the two passes use the parsed turns. The behaviour is the same: a later file still replaces an earlier one's turns for the same model and scenario. No other benchmark code was changed.
- **The earlier "no clean summary".** I could not reproduce a hang. One verification run used Python's memory tracing (`-X tracemalloc`), which made the suite run very slowly for over 15 minutes, still using CPU but producing no new output. I stopped it, then re-ran without memory tracing, as below.

### 11.3 Test results (actual output)

All three Python runs used `PROVIDER=mock` and the project's `.venv`.

| Run | Command | Result | Exit code |
|---|---|---|---|
| As requested | `python -m unittest discover -s tests -v` | Ran 428 tests, **OK** (0 failures, 0 errors) | **0** |
| Warnings as errors | `python -W error::ResourceWarning -m unittest discover -s tests -t .` | Ran 428 tests, OK | **0** |
| Warnings always shown | `python -W always::ResourceWarning -m unittest discover -s tests -v` | Ran 428 tests, OK; **0 ResourceWarnings** in the output | **0** |
| Frontend type check | `npx tsc --noEmit` | passed | 0 |
| Production build | `npm run build` | built | 0 |
| Frontend tests | `npm run test:endings` | **47/47 pass**, 0 fail | 0 |

The total stays at 428: the new denial cases were added inside an existing test.

### 11.4 Safety review (code read again, plus tests)

- **Recovered dialogue is still checked.** Every reply, recovered or not, goes through `checks.sanitize` (`mira_ai.speak`). Recovered or irregular output, or output with extra fields, also gets `checks.auto_flags` run on everything outside the reply. Tests: `test_11_*`, `test_11b_*`, `test_12_*`, `test_13b_*`.
- **Malformed metadata does not discard dialogue.** A malformed `remember`, a truncated `emotion` or an unknown face leaves the reply intact; the bad field becomes absent. Tests: `test_2_*`, `test_9_*`.
- **Invalid labels are dropped.** Emotion, expression or intent values not on the game's lists become `None`. Python then picks the face and uses the keyword reading of intent. Tests: `test_3_4_*`, `test_4_*`, `test_5_*`.
- **State-changing fields are ignored.** Extra fields (trust, affection, obsession, inventory, ending and so on) are dropped and listed in `ignored_fields`. Test `test_13_*` checks that the relationship stats are identical with and without them. Neither `mira_output` nor the model's response touches stats, rooms, events, inventory or endings. Intent still only selects a fixed, Python-defined event.
- **No evaluation of model text.** `mira_output` uses only `json.loads` and regular expressions; it has no `eval` or `exec`.
- **Mock provider.** `call_model` returns `None` in mock mode, `status()["structured_output"]` is `None`, and the game uses its contextual fallback (`test_14_*`). The full suite runs entirely on mock.

### 11.5 Provider and production configuration

- **Production model:** `.env` still sets `OPENAI_MODEL=gpt-4.1-mini`. `.env` is git-ignored and untracked. Its last modification time is 2026-12-17 14:50 (+07:00), before Phase 4.1.2 began. It was not edited.
- **Structured output** is sent only to the four models in `llm.MODEL_PROFILES`, each verified live on 2026-12-17. Any other model gets the plain request. If a model refuses the schema, the game retries once without it. `OPENAI_STRUCTURED=0` turns it off.
- **Reasoning settings:** no profile sets `reasoning_effort`, so no reasoning parameter is ever sent by the game. Benchmark `--reasoning-effort` overrides exist only in `tools/benchmark/` and label the run.
- **Output budget:** production is unchanged at 300 tokens for gpt-4.1-mini.
- **The 600 budget.** gpt-6-luna's 600-token budget is a per-model profile entry in `app/llm.py`, not only a benchmark flag. It takes effect only if `OPENAI_MODEL` is set to `gpt-6-luna`, so it does not affect production today. If you prefer it to live only in the benchmark, remove that entry, and gpt-6-luna would then use 300.
- **Keys:** I searched the full git diff, the reports, `tools/`, `tests/`, `app/` and `.cache/benchmark/` for the OpenAI and ElevenLabs keys from `.env`, and for any `sk-…` pattern. No matches.

### 11.6 Files changed during final QA

| File | Change |
|---|---|
| `app/persona.py` | "No, darling" accepted only as an answer to a repeated question (`ANSWER_NO`, `_denied`); the first fix's broad pattern removed from `DENIAL` |
| `tests/test_phase411_remediation.py` | Innocent-denial case kept; five disclosure cases added |
| `tools/benchmark/run_benchmark.py` | `_rescore_files` closes its files (`with`) |
| `PHASE_4_1_2_JSON_RELIABILITY_REPORT.md` | This section; issue 1 in section 9 marked fixed |

**Not touched:**
- voice files (`app/voice.py`, `app/voice_presets.py`, `Mira_figma/src/voice.ts`);
- artwork and sprites;
- `app/sprites.py`, `app/relationship.py`, `app/mansion.py`;
- endings, garden and progression;
- narrative secret text;
- `.env`.

`git status` shows no changes under `Mira_figma/` and none to these files.

### 11.7 Final git status (2026-12-21)

- **Branch and HEAD:** `master` at `22ec947`. Phase 3 is `059c00aaa14b6fd30423e17f55202e0b227911a9` and Phase 3.5 is `22ec947cf70118603d033cac73266daf63a3784b`, both intact.
- **Staged:** nothing.
- **Modified (tracked):** `app/checks.py`, `app/conversation.py`, `app/emotion_map.py`, `app/llm.py`, `app/mira_ai.py`, `app/persona.py`, `app/recall.py`.
- **Untracked, Phase 4:**
  - `app/mira_output.py`;
  - `tests/test_phase41_benchmark.py`, `tests/test_phase411_remediation.py`, `tests/test_phase412_json.py`;
  - `tools/benchmark/`;
  - the four reports: `PHASE_4_1_ARCHITECTURE_AUDIT.md`, `PHASE_4_1_BENCHMARK_PLAN.md`, `PHASE_4_1_1_REMEDIATION_REPORT.md` and this one.
- **Untracked, reference material (untouched):** `Mira visual overhaul plan.pdf`, `mira asset audit.pdf`, `supply_reference/`, `live2d_prep/`.
- **Benchmark results:** in `.cache/benchmark/` (git-ignored), preserved.
- Nothing committed or pushed.

### 11.8 Remaining known issues

Issues 2 to 5 in section 9 still stand. In addition:
- The denial correction is verified by unit tests only. No live model run was made, so its effect on benchmark fallbacks has not been measured.
- Two `python` processes on this machine started at 14:57 (+07:00), before this QA began. They were not started by me and were left alone.

**Readiness.** Every completion criterion was met in this verification. Phase 4.1 to 4.1.2 is ready for your commit approval. I've stopped here: no commit, no push, no Phase 4.2 and no model change.
