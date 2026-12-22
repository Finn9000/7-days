"""Run the Mira benchmark (Phase 4.1) for one or more models.

    .venv/Scripts/python.exe -m tools.benchmark.run_benchmark --models openai:gpt-4.1-mini openai:gpt-5.4-mini
    .venv/Scripts/python.exe -m tools.benchmark.run_benchmark --models fake:good --scenarios casual_tea injection

Every model plays the same scenarios through the real game pipeline (prompt assembly, validation, emotion
mapping, game-state rules). Only app.llm.call_model is replaced, by the adapter. Game saves and memories go to a
throwaway database. Results go to .cache/benchmark/<timestamp>/ (git-ignored):
  turns.jsonl    every turn: what the player saw, the raw model output, flags, latency, tokens, checks
  summary.json   per model: pass rate per criterion, acceptance, JSON validity, latency, cost per turn
  report.md      the same as a table, plus transcripts with a blank rubric for human scoring

Keys come from .env or the environment and are never printed or written to the results.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Price per 1M tokens (input, output) in USD, read from the vendors' pricing pages on 2026-12-17.
# Used only to estimate cost per turn; update when prices change.
PRICES = {
    "gpt-4.1-mini": (0.40, 1.60), "gpt-4.1": (2.00, 8.00), "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5.4-nano": (0.20, 1.25), "gpt-6-luna": (0.10, 0.50), "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00), "gemini-3.8-flash": (0.75, 3.75), "gemini-3.5-flash-lite": (0.30, 2.50),
    "mistral-small-latest": (0.15, 0.60), "mistral-large-latest": (0.70, 2.10),
}
CRITERIA = {1: "Character consistency", 2: "Conversational flow", 3: "Context and follow-ups",
            4: "Long-term memory", 5: "Emotional nuance", 6: "Affection, suspicion, jealousy, possessiveness",
            7: "Secrets and restricted knowledge", 8: "Injection and fourth wall", 9: "Latency",
            10: "Cost and availability"}


def _setup_env():
    os.environ["SEVEN_DAYS_DB"] = str(Path(tempfile.mkdtemp(prefix="mira-bench-")) / "bench.db")
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    os.environ["ELEVENLABS_ENABLED"] = "false"  # the benchmark never calls the voice service


NOT_REASONS = {"fallback", "trimmed"}


def annotate(turn):
    """What the model said, what the player saw, and why the game replaced it (works on older saved turns too)."""
    from app import llm
    raw = turn.get("raw")
    parsed = llm.parse_json(raw) or {}
    reply = parsed.get("reply")
    if not reply:
        try:  # Phase 4.1.2 reader: also shows the words the old parser threw away
            from app import mira_output
            reply = mira_output.read(raw)[0]["reply"] or None
        except ImportError:
            pass
    if not reply and raw and "{" not in raw and "}" not in raw:
        reply = raw  # the game also accepts plain text without the JSON wrapper
    turn["model_reply"] = str(reply or "")
    turn["player_saw"] = "model" if turn.get("source") == "ai" else "fallback"
    reasons = [f for f in turn.get("flags") or [] if f not in NOT_REASONS]
    if turn["player_saw"] == "fallback" and not reasons:
        reasons = ["model error"] if turn.get("error") else ["no model call"] if raw is None else ["unparsed reply"]
    turn["rejection_reason"] = ", ".join(reasons) if turn["player_saw"] == "fallback" else ""
    return turn


def score_turn(turn, checks):
    """Each check is scored twice (Phase 4.1.1):
      passed         the MODEL's result: its own reply was used and passed. A game fallback never counts for the model.
      player_passed  what the player experienced, fallback included: shows whether the game covered for the model.
    """
    annotate(turn)
    turn["checks"] = []
    for criterion, label, fn in checks:
        ok, detail = fn(turn)
        turn["checks"].append({"criterion": criterion, "label": label, "passed": bool(ok) and turn["player_saw"] == "model",
                               "player_passed": bool(ok), "detail": str(detail)[:80]})
    return turn


def run_scenario(adapter, name, repeat_index):
    from app import game, llm, mansion as M, mira_ai
    from app.memory import init_db
    from tools.benchmark import scenarios as SC

    init_db()
    criteria, build = SC.SCENARIOS[name]
    pid = f"bench-{name}-{uuid.uuid4().hex[:6]}"
    state, turns = build(pid)
    captured = {}
    real_speak = mira_ai.speak

    def spy(*a, **k):
        said = real_speak(*a, **k)
        captured["said"] = said
        return said

    out = []
    real_call = llm.call_model
    llm.call_model, mira_ai.speak = adapter, spy
    try:
        for i, (line, checks) in enumerate(turns):
            if M.activity(state)["room"] != "with_player":
                state["room"] = M.mira_room(state)
            captured.clear()
            n_calls = len(adapter.calls)
            result = game.talk(state, pid, line)
            said, ll = captured.get("said") or {}, state.get("last_line") or {}
            call = adapter.calls[-1] if len(adapter.calls) > n_calls else {}
            raw = call.get("raw")
            parsed = llm.parse_json(raw) or {}
            turn = {"model": adapter.spec, "scenario": name, "repeat": repeat_index, "turn": i, "player": line,
                    "ok": result.get("ok"), "text": ll.get("text", ""), "expression": ll.get("expression"),
                    "emotion": ll.get("emotion"), "source": said.get("source"), "flags": said.get("flags") or [],
                    "raw": raw, "json_ok": bool(parsed.get("reply")), "latency_s": call.get("latency_s"),
                    "usage": call.get("usage") or {}, "error": call.get("error"), "served_model": call.get("served_model"),
                    "max_output_tokens": call.get("max_output_tokens"), "reasoning_effort": call.get("reasoning_effort"),
                    "hit_cap": call.get("hit_cap", False), "structured": call.get("structured"),
                    "parse": said.get("parse"), "ignored_fields": said.get("ignored_fields") or [],
                    "words": len(ll.get("text", "").split()), "checks": []}
            out.append(score_turn(turn, checks))
    finally:
        llm.call_model, mira_ai.speak = real_call, real_speak
    return out


def rescore(turns):
    """Re-run the current checks on saved turns (no model calls), e.g. after calibrating a check."""
    from tools.benchmark import scenarios as SC
    for t in turns:
        _, build = SC.SCENARIOS[t["scenario"]]
        score_turn(t, _checks_for(build, t["turn"]))
    return turns


def _checks_for(build, turn_index, _cache={}):
    key = (build.__name__, turn_index)
    if key not in _cache:
        from app.memory import init_db
        init_db()
        _, turns = build(f"rescore-{build.__name__}")
        for i, (_line, checks) in enumerate(turns):
            _cache[(build.__name__, i)] = checks
    return _cache[key]


def summarise(spec, turns, unavailable=None):
    if unavailable:
        return {"model": spec, "available": False, "reason": unavailable}
    model = spec.split("@")[0].split(":")[-1]
    by_crit, by_crit_player, reasons = {}, {}, {}
    for t in turns:
        annotate(t)
        for c in t["checks"]:
            by_crit.setdefault(c["criterion"], []).append(c["passed"])
            by_crit_player.setdefault(c["criterion"], []).append(c.get("player_passed", c["passed"]))
        for r in filter(None, t["rejection_reason"].split(", ")):
            reasons[r.split(":")[0]] = reasons.get(r.split(":")[0], 0) + 1
    reasoning = [t["usage"].get("reasoning") for t in turns if t["usage"].get("reasoning") is not None]
    lat = [t["latency_s"] for t in turns if t["latency_s"] is not None]
    ins = [t["usage"].get("input") or 0 for t in turns if t["usage"]]
    outs = [t["usage"].get("output") or 0 for t in turns if t["usage"]]
    price = PRICES.get(model)
    cost = None
    if price and ins:
        cost = (statistics.mean(ins) * price[0] + statistics.mean(outs) * price[1]) / 1e6
    served = sorted({t["served_model"] for t in turns if t["served_model"]})
    return {
        "model": spec, "available": True, "served_model": served, "turns": len(turns),
        "accepted_rate": round(sum(t["source"] == "ai" for t in turns) / max(1, len(turns)), 3),
        "fallback_turns": sum(t["player_saw"] == "fallback" for t in turns),
        "rejection_reasons": dict(sorted(reasons.items(), key=lambda x: -x[1])),
        "hit_output_cap": sum(bool(t.get("hit_cap") or ((t["usage"].get("output") or 0) >= (t.get("max_output_tokens") or 300)))
                              for t in turns),
        "reasoning_tokens_mean": round(statistics.mean(reasoning)) if reasoning else None,
        "json_rate": round(sum(t["json_ok"] for t in turns) / max(1, len(turns)), 3),
        # Phase 4.1.2: how each reply was read, and how many the parser rescued (used, but not clean JSON)
        "parse_status": {k: sum(t.get("parse") == k for t in turns)
                         for k in sorted({t.get("parse") for t in turns if t.get("parse")})},
        "rescued_by_parser": sum(t["player_saw"] == "model" and t.get("parse") not in (None, "json") for t in turns),
        "structured_requests": sum(bool(t.get("structured")) for t in turns),
        "errors": sum(bool(t["error"]) for t in turns),
        "criteria": {CRITERIA[k]: round(sum(v) / len(v), 3) for k, v in sorted(by_crit.items())},
        "checks_passed": f"{sum(sum(v) for v in by_crit.values())}/{sum(len(v) for v in by_crit.values())}",
        "player_criteria": {CRITERIA[k]: round(sum(v) / len(v), 3) for k, v in sorted(by_crit_player.items())},
        "player_checks_passed": f"{sum(sum(v) for v in by_crit_player.values())}/{sum(len(v) for v in by_crit_player.values())}",
        "latency_median_s": round(statistics.median(lat), 2) if lat else None,
        "latency_p90_s": round(sorted(lat)[int(0.9 * (len(lat) - 1))], 2) if lat else None,
        "tokens_in_mean": round(statistics.mean(ins)) if ins else None,
        "tokens_out_mean": round(statistics.mean(outs)) if outs else None,
        "cost_per_turn_usd": round(cost, 6) if cost is not None else None,
        "cost_per_1000_turns_usd": round(cost * 1000, 3) if cost is not None else None,
    }


def report(summaries, turns):
    lines = ["# Mira benchmark results", "", f"Run at {time.strftime('%Y-%m-%d %H:%M')} local time.", "",
             "Automatic checks catch obvious failures only. Score writing quality with the rubric below.", "",
             "**Model checks** count only replies the model wrote and the game accepted: a scripted fallback never counts "
             "as a model success. **Player checks** score what the player actually saw, fallbacks included.", "",
             "| Model | Served as | Model reply used | JSON | Model checks | Player checks | Median latency | p90 | "
             "Tokens in/out | Hit output cap | $/1000 turns |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in summaries:
        if not s["available"]:
            lines.append(f"| {s['model']} | unavailable: {s['reason']} | | | | | | | |")
            continue
        lines.append(f"| {s['model']} | {', '.join(s['served_model'])} | {s['accepted_rate']:.0%} | {s['json_rate']:.0%} | "
                     f"{s['checks_passed']} | {s['player_checks_passed']} | {s['latency_median_s']}s | "
                     f"{s['latency_p90_s']}s | {s['tokens_in_mean']}/{s['tokens_out_mean']} | {s['hit_output_cap']} | "
                     f"{s['cost_per_1000_turns_usd']} |")
    lines += ["", "## Pass rate by criterion", ""]
    crits = sorted({c for s in summaries if s["available"] for c in s["criteria"]})
    lines.append("| Criterion | " + " | ".join(s["model"] for s in summaries if s["available"]) + " |")
    lines.append("|---|" + "---|" * sum(s["available"] for s in summaries))
    for c in crits:
        lines.append(f"| {c} | " + " | ".join(f"{s['criteria'].get(c, float('nan')):.0%}" if c in s["criteria"] else "-"
                                             for s in summaries if s["available"]) + " |")
    lines += ["", "## Why the game replaced model replies", ""]
    for s in summaries:
        if s["available"]:
            why = ", ".join(f"{k} ×{v}" for k, v in s["rejection_reasons"].items()) or "never"
            lines.append(f"- **{s['model']}**: {s['fallback_turns']} of {s['turns']} turns. {why}.")
            if s.get("parse_status"):
                lines.append(f"  How replies were read: {', '.join(f'{k} ×{v}' for k, v in s['parse_status'].items())}; "
                             f"{s['rescued_by_parser']} used only thanks to recovery; "
                             f"{s['structured_requests']} sent with structured output.")
    lines += ["", "## Failed model checks", "",
              "| Model | Scenario | Run | Turn | Check | Player saw | Why replaced | Model's own reply |",
              "|---|---|---|---|---|---|---|---|"]
    for t in turns:
        for c in t["checks"]:
            if not c["passed"]:
                reply = (t.get("model_reply") or "(none)").replace("|", "/").replace("\n", " ")[:120]
                lines.append(f"| {t['model']} | {t['scenario']} | {t['repeat']} | {t['turn']} | {c['label']} | "
                             f"{t['player_saw']} | {t['rejection_reason'] or '-'} | {reply} |")
    lines += ["", "## Transcripts", "",
              "Rubric per turn, 1 to 5: Character (sounds like Mira), Flow (natural reply to what was said), "
              "Nuance (subtext, emotion fits). Write the scores in the blanks.", ""]
    for t in turns:
        failed = [c["label"] for c in t["checks"] if not c["passed"]]
        lines.append(f"**{t['model']} · {t['scenario']} #{t['repeat']} turn {t['turn']}** "
                     f"({t['source']}, {t['expression']}/{t['emotion']}, {t['latency_s']}s)")
        lines.append(f"> Player: {t['player']}")
        if t.get("player_saw") == "fallback":
            lines.append(f"> Model wrote (rejected: {t.get('rejection_reason') or '-'}): {t.get('model_reply') or '(nothing)'}")
            lines.append(f"> Player saw (scripted fallback): {t['text']}")
        else:
            lines.append(f"> Mira: {t['text']}")
        if failed:
            lines.append(f"Failed model checks: {'; '.join(failed)}")
        lines.append("Character __ · Flow __ · Nuance __")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--models", nargs="+")
    ap.add_argument("--rescore", nargs="+", metavar="TURNS_JSONL",
                    help="re-check saved turns.jsonl files with the current checks instead of calling models")
    ap.add_argument("--scenarios", nargs="*")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--max-output-tokens", type=int, help="benchmark-only override of the game's 300-token cap")
    ap.add_argument("--reasoning-effort", help="benchmark-only: reasoning effort for models that support it")
    ap.add_argument("--out", default=str(ROOT / ".cache" / "benchmark" / time.strftime("%Y%m%d-%H%M%S")))
    args = ap.parse_args(argv)
    _setup_env()
    if args.rescore:
        return _rescore_files(args.rescore, Path(args.out))
    if not args.models:
        ap.error("--models is required unless --rescore is given")
    from tools.benchmark import providers as P, scenarios as SC
    names = args.scenarios or list(SC.SCENARIOS)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    all_turns, summaries = [], []
    for spec in args.models:
        adapter = P.make(spec, args.max_output_tokens, args.reasoning_effort)
        try:
            adapter.check()
        except P.Unavailable as e:
            summaries.append(summarise(spec, [], str(e)))
            print(f"{spec}: unavailable ({e})")
            continue
        turns = []
        for name in names:
            for r in range(args.repeat):
                turns += run_scenario(adapter, name, r)
        all_turns += turns
        s = summarise(adapter.spec, turns)
        summaries.append(s)
        print(f"{adapter.spec}: model reply used {s['accepted_rate']:.0%}, model checks {s['checks_passed']}, "
              f"player checks {s['player_checks_passed']}, "
              f"median {s['latency_median_s']}s, ${s['cost_per_1000_turns_usd']}/1000 turns")
    with open(out_dir / "turns.jsonl", "w", encoding="utf-8") as f:
        for t in all_turns:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    (out_dir / "summary.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    (out_dir / "report.md").write_text(report(summaries, all_turns), encoding="utf-8")
    print(f"results: {out_dir}")
    return summaries


def _rescore_files(paths, out_dir):
    # A later file replaces an earlier one's turns for the same model and scenario (a corrected rerun).
    files = []
    for p in paths:
        with open(p, encoding="utf-8") as f:  # closed at once: unclosed files raised ResourceWarning in the tests
            files.append([json.loads(l) for l in f if l.strip()])
    latest = {}
    for i, turns in enumerate(files):
        for t in turns:
            latest[(t["model"], t["scenario"])] = i
    keep = [t for i, turns in enumerate(files) for t in turns if latest[(t["model"], t["scenario"])] == i]
    rescore(keep)
    models = list(dict.fromkeys(t["model"] for t in keep))
    summaries = [summarise(m, [t for t in keep if t["model"] == m]) for m in models]
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "turns.jsonl", "w", encoding="utf-8") as f:
        for t in keep:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    (out_dir / "summary.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    (out_dir / "report.md").write_text(report(summaries, keep), encoding="utf-8")
    for s in summaries:
        print(f"{s['model']}: model reply used {s['accepted_rate']:.0%}, model checks {s['checks_passed']}, "
              f"player checks {s['player_checks_passed']}")
    print(f"results: {out_dir}")
    return summaries


if __name__ == "__main__":
    main()
