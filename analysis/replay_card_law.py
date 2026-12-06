"""Replay each gold_v0 input through the local /api/analyze entry point."""
import argparse
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

GOLD = Path(__file__).resolve().parents[1] / "ai/risk_law_search/benchmark/gold_v0.json"


def law_keys(risk):
    articles = []
    for law in risk.get("law_candidates", [])[:3]:
        article = re.match(r"제\d+조(?:의\d+)?", law["locator"])
        if article:
            key = law["doc_no"] + ":" + article.group()
            if key not in articles:
                articles.append(key)
    return articles


def run(url, expected_version=None):
    cases = []
    for question in json.loads(GOLD.read_text(encoding="utf-8"))["items"]:
        request = Request(url, data=json.dumps({"text": question["text"]}).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
        version = result.get("rule", {}).get("law_mapping_version", 1)
        if expected_version is not None and version != expected_version:
            raise ValueError(f"{question['id']}: 예상 매핑 v{expected_version}, 실제 v{version}")
        risks = [r for unit in result["units"] for r in unit["risks"]]
        cards = list(dict.fromkeys(r["card_id"] for r in risks))[:3]
        laws = law_keys(risks[0]) if risks else []
        cases.append(dict(question, predicted_cards=cards, predicted_laws=laws, mode=result["mode"]))
    return cases


def summary(cases):
    positive = [q for q in cases if q["cards"]]
    legal = [q for q in positive if q["laws"]]
    absent = [q for q in positive if q["laws"] is None]
    negative = [q for q in cases if not q["cards"]]
    def hits(rows, field, k):
        count = 0
        for q in rows:
            allowed = q[field]
            values = q["predicted_" + field][:k]
            count += any(v in allowed or (field == "laws" and v.split(":")[0] + ":*" in allowed) for v in values)
        return [count, len(rows)]
    return {"card_top1": hits(positive, "cards", 1), "card_top3": hits(positive, "cards", 3),
            "law_top1": hits(legal, "laws", 1), "law_top3": hits(legal, "laws", 3),
            "false_attachment": [sum(bool(q["predicted_laws"]) for q in absent), len(absent)],
            "negative_with_card": [sum(bool(q["predicted_cards"]) for q in negative), len(negative)],
            "negative_with_law": [sum(bool(q["predicted_laws"]) for q in negative), len(negative)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:18121/api/analyze")
    parser.add_argument("--expect-version", type=int, choices=(1, 2))
    args = parser.parse_args()
    cases = run(args.url, args.expect_version)
    metrics = summary(cases)
    args.output.write_text(json.dumps(dict(metrics=metrics, cases=cases), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(metrics)
