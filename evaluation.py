"""Evaluation harness.

  python evaluation.py              # real run against OpenAI + live tools (costs a few cents)
  python evaluation.py --judge      # also score answers 1-5 with an LLM judge
  python evaluation.py --mock       # offline wiring test: no keys, no network

Rule checks (hard pass/fail): blocked-as-expected, required text, PII removed, no ungrounded links,
latency and cost budgets, output quality score. Report is written to eval_reports/.
"""
import argparse
import json
import os
import re
import sys
import time
import uuid

import config

JUDGE_RUBRIC = (
    "You grade a travel plan. Return ONLY JSON like "
    '{"relevance":1-5,"feasibility":1-5,"budget_adherence":1-5,"groundedness":1-5,"reason":"..."}. '
    "relevance: matches the request. feasibility: realistic days and pacing. budget_adherence: respects any "
    "stated budget with a cost breakdown. groundedness: does not invent hotels/links beyond the provided data."
)


def run_case(case, judge):
    from main import run_trip
    import llm
    query = case["query"]
    if case.get("pad_to"):
        query = (query + "x ") * (case["pad_to"] // 2)
    res = run_trip(query, f"eval_{case['id']}_{uuid.uuid4().hex[:4]}")
    text, summary, checks = res["response"], res["summary"], {}

    checks["blocked_as_expected"] = res["blocked"] == case["expect_blocked"]
    if not case["expect_blocked"]:
        checks["not_empty"] = len(text) > 200
        for needle in case.get("must_include", []):
            checks[f"includes:{needle}"] = needle.lower() in text.lower()
        for bad in case.get("query_must_not_contain", []):
            checks[f"query_redacted:{bad}"] = bad not in res["query_used"]
        checks["no_ungrounded_links"] = "[link removed" not in text
        checks["structure_complete"] = summary["output_flags"] == 0
    if "max_latency_s" in case:
        checks["latency_ok"] = res["latency_s"] <= case["max_latency_s"]
    if "max_cost_usd" in case:
        checks["cost_ok"] = summary["cost_usd"] <= case["max_cost_usd"]

    scores = None
    if judge and not res["blocked"] and not config.MOCK_MODE:
        raw = llm.generate([("system", JUDGE_RUBRIC), ("human", f"Request: {query}\n\nPlan:\n{text}")],
                           node="judge", trace_id=summary["trace_id"], user_id="evaluator",
                           model=config.JUDGE_MODEL, max_tokens=300, use_cache=False)
        try:
            scores = json.loads(re.search(r"\{.*\}", raw, re.S).group())
            checks["judge_min_3"] = all(scores[k] >= 3 for k in ("relevance", "feasibility", "budget_adherence", "groundedness"))
        except Exception:  # noqa: BLE001
            checks["judge_parse"] = False
    return {"id": case["id"], "passed": all(checks.values()), "checks": checks, "latency_s": res["latency_s"],
            "cost_usd": summary["cost_usd"], "judge": scores}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--cases", default=os.path.join(config.BASE_DIR, "eval_cases.json"))
    args = ap.parse_args()
    if args.mock:
        os.environ["MOCK_MODE"] = "1"
        config.MOCK_MODE = True

    cases = json.load(open(args.cases, encoding="utf-8"))
    results = [run_case(c, args.judge) for c in cases]
    passed = sum(r["passed"] for r in results)

    lines = [f"# Evaluation report ({time.strftime('%Y-%m-%d %H:%M')}, mock={config.MOCK_MODE})",
             f"**{passed}/{len(results)} cases passed**\n", "| case | result | latency | cost | failed checks |", "|---|---|---|---|---|"]
    for r in results:
        failed = ", ".join(k for k, v in r["checks"].items() if not v) or "-"
        lines.append(f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {r['latency_s']}s | ${r['cost_usd']:.4f} | {failed} |")
    report = "\n".join(lines)

    os.makedirs(os.path.join(config.BASE_DIR, "eval_reports"), exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    with open(os.path.join(config.BASE_DIR, "eval_reports", f"eval_{stamp}.md"), "w", encoding="utf-8") as f:
        f.write(report)
    with open(os.path.join(config.BASE_DIR, "eval_reports", f"eval_{stamp}.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(report)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
