import argparse
import json
import statistics
import time
from collections import Counter
from pathlib import Path

from llm import MODEL, PROVIDER
from router import ROUTER_PROMPT, TOOL_TO_ROUTE, route

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "eval" / "golden_v2.jsonl"
ROUTES = ["lore", "timeline", "character", "none"]  # none: out of scope (never a golden route)

# Args the router must produce, beyond picking the right tool.
NEEDS_QUESTION = {"q015", "q018", "q036"}                      # "what has X done since <title>"
NEEDS_TITLE = {"q033", "q034", "q035", "q036", "q037", "q038"}  # release-order questions


def load_questions(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def args_problem(q: dict, decision: dict) -> str | None:
    if decision["tool"] != "timeline":
        return None
    a = decision["args"]
    if q["id"] in NEEDS_QUESTION and not a.get("question"):
        return "timeline without a question"
    if q["id"] in NEEDS_TITLE and not (a.get("from_title") or a.get("to_title")):
        return "timeline without a title"
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the router")
    parser.add_argument("--file", type=Path, default=GOLDEN)
    parser.add_argument("--out", type=Path, help="also write the report to this file")
    args = parser.parse_args()

    lines = []

    def out(text: str = "") -> None:
        print(text)
        lines.append(text)

    questions = load_questions(args.file)
    route("Who is Thor?")  # warm-up: loads the model so the first timing isn't a cold start

    out(f"Router: provider={PROVIDER} model={MODEL} prompt={ROUTER_PROMPT}  ({len(questions)} questions)\n")    
    rows, latencies = [], []
    for i, q in enumerate(questions, start=1):
        t0 = time.perf_counter()
        decision = route(q["question"])
        latencies.append((time.perf_counter() - t0) * 1000)

        predicted = TOOL_TO_ROUTE[decision["tool"]]
        problem = args_problem(q, decision)
        rows.append((q, predicted, decision, problem))
        mark = "ok" if predicted == q["route"] and not problem else "MISS"
        out(f"[{i}/{len(questions)}] {q['id']} {q['route']:>9} -> {predicted:<9} {mark}")

    routed = sum(1 for q, pred, _, _ in rows if pred == q["route"])
    fully = sum(1 for q, pred, _, problem in rows if pred == q["route"] and not problem)
    out(f"\n=== Accuracy ===")
    out(f"route correct:          {routed}/{len(rows)} = {routed / len(rows):.1%}")
    out(f"route + args correct:   {fully}/{len(rows)} = {fully / len(rows):.1%}")

    confusion = Counter((q["route"], pred) for q, pred, _, _ in rows)
    out("\n=== Confusion matrix (rows = label, columns = router) ===")
    out(f"{'':<11}" + "".join(f"{r:>11}" for r in ROUTES))
    for true in ROUTES:
        out(f"{true:<11}" + "".join(f"{confusion[(true, pred)]:>11}" for pred in ROUTES))

    misroutes = [(q, pred, d) for q, pred, d, _ in rows if pred != q["route"]]
    out(f"\n=== Misroutes ({len(misroutes)}) ===")
    for q, pred, d in misroutes:
        out(f"{q['id']} [{q['route']} -> {pred}] {q['question']}")
        out(f"   args: {d['args']}" + (f"   fallback: {d['reason']}" if d["fallback"] else ""))

    bad_args = [(q, d, problem) for q, pred, d, problem in rows if pred == q["route"] and problem]
    out(f"\n=== Right tool, wrong args ({len(bad_args)}) ===")
    for q, d, problem in bad_args:
        out(f"{q['id']} {problem}: {q['question']}")
        out(f"   args: {d['args']}")

    fallbacks = [(q, d) for q, _, d, _ in rows if d["fallback"]]
    out(f"\n=== Fallbacks ({len(fallbacks)}) ===")
    for q, d in fallbacks:
        out(f"{q['id']} {d['reason']}")

    out(f"\n=== Latency (warm) ===")
    out(f"p50: {statistics.median(latencies):.0f} ms   max: {max(latencies):.0f} ms")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()