"""Offline evaluation harness for Google Places matching guards (common.places).

Runs golden cases covering exact matches, branch/area/romanization suffixes,
extra-word false-positive traps ('옛집' -> '옛집국수'), Korean district
mismatches, unnamed placeholders, and hours/phone non-names.

Usage:
    python3 .claude/scripts/youtube/eval_matching.py [--fixture PATH] [--json]
"""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common.places import looks_like_non_name, looks_unnamed, venue_warning  # noqa: E402

DEFAULT_FIXTURE = Path(__file__).resolve().parent / "tests" / "fixtures" / "matching_eval.json"


def classify_case(case: dict) -> tuple[str, str | None]:
    name = case.get("name") or ""
    if looks_like_non_name(name):
        return "NOT_SEARCHED", "non-name pattern"
    if looks_unnamed(name):
        return "NOT_SEARCHED", "unnamed placeholder"
    warning = venue_warning(
        name,
        case.get("displayName") or "",
        case.get("area") or "",
        case.get("address") or "",
        case.get("aliases") or (),
    )
    if warning:
        return "HOLD", warning
    return "ACCEPT", None


def evaluate(fixture_path: Path = DEFAULT_FIXTURE) -> dict:
    data = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
    cases = data["cases"]
    results = []
    tp = fp = fn = tn = exact = 0
    for case in cases:
        predicted, reason = classify_case(case)
        expected = case["expected"]
        ok = predicted == expected
        if ok:
            exact += 1
        # Positive class = ACCEPT (auto-matched venue sent without mismatch warning).
        if predicted == "ACCEPT" and expected == "ACCEPT":
            tp += 1
        elif predicted == "ACCEPT" and expected != "ACCEPT":
            fp += 1
        elif predicted != "ACCEPT" and expected == "ACCEPT":
            fn += 1
        else:
            tn += 1
        results.append({
            "id": case["id"],
            "expected": expected,
            "predicted": predicted,
            "ok": ok,
            "reason": reason,
        })
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    return {
        "fixture": str(fixture_path),
        "total": len(cases),
        "exact": exact,
        "accuracy": exact / len(cases) if cases else 1.0,
        "acceptPrecision": precision,
        "acceptRecall": recall,
        "falseAccepts": fp,
        "falseHolds": fn,
        "trueAccepts": tp,
        "trueRejects": tn,
        "failures": [r for r in results if not r["ok"]],
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    summary = evaluate(args.fixture)
    if args.as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"matching eval: {summary['exact']}/{summary['total']} exact "
            f"(accept precision={summary['acceptPrecision']:.2%}, "
            f"recall={summary['acceptRecall']:.2%}, "
            f"false_accepts={summary['falseAccepts']}, "
            f"false_holds={summary['falseHolds']})"
        )
        for fail in summary["failures"]:
            print(f"  FAIL {fail['id']}: expected={fail['expected']} predicted={fail['predicted']} ({fail['reason']})")
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
