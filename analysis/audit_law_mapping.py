"""Re-score frozen benchmark cards and list all empty v2 recommendations."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from ai.law_direct_duties import applicable_candidates
from ai.risk_law_search.cards import load_cards
from ai.risk_law_search.laws import load_laws

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "ai/risk_law_search/benchmark"
# Manually compared task and scope with the 2026-03-02 archived regulation.
REVIEW = {
    "FOOD-05-C1": "art3:p1", "OPS-03-H1": "art3:p1", "OPS-07-H1": "art3:p1",
    "OPS-09-C1": "art3:p1", "EDU-H02": "art3:p1", "EDU-C1": "art3:p1",
    "FOOD-08-C2": "art92:p1", "OPS-14-C1": "art92:p1", "FOOD-07-C1": "art86:p6",
}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def score(keys, gold):
    return any(key in gold or key.split(":")[0] + ":*" in gold for key in keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rank-dir", type=Path, help="Optional offline top-ten cache for this mapping")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    bundle = read(ROOT / "contracts/cards_law_mapping_v2.json")
    mapping = bundle["cards"]
    source = ROOT / "docs/chroma"
    cards, _ = load_cards(source / "risk_card_data.md")
    cards += load_cards(ROOT / "ai/risk_law_search/vehicle_fire_card.jsonl")[0]
    laws = {u["id"]: u for u in load_laws(source)[1]}
    old = {r["id"]: r for r in read(BENCH / "results_20261120_45cmp_c/compare_45.json")["items"]}
    cases = []
    for question in read(BENCH / "gold_v0.json")["items"]:
        case = old[question["id"]]
        assert case["text"] == question["text"]
        risk = (case["risks"] or [{}])[0]
        card = risk.get("card")
        gold = question["laws"]
        before = [risk["a_law"]] if risk.get("a_law") else []
        after = []
        entries = applicable_candidates(mapping[card]["candidates"], risk["unit"]) if card else []
        for candidate in entries:
            unit = laws[candidate["id"]]
            after.append(unit["doc_no"] + ":" + unit["article"])
        group = "정답 있음" if "a_hit" in case else "근거 불분명" if "a_attached" in case else "제외"
        row = {"문항": question["id"], "그룹": group, "고정카드": card, "허용조문": "|".join(gold or []),
               "v1 추천": "|".join(before), "v2 추천": "|".join(after)}
        for prefix, pred in (("v1", before), ("v2", after)):
            row[prefix + " Top1"] = int(score(pred[:1], gold)) if group == "정답 있음" else ""
            row[prefix + " Top3"] = int(score(pred[:3], gold)) if group == "정답 있음" else ""
            row[prefix + " 부착"] = int(bool(pred)) if group == "근거 불분명" else ""
        if group == "정답 있음":
            assert row["v1 Top1"] == case["a_hit"]
        cases.append(row)
    write_csv(args.output / "gold-v0-paired.csv", cases)
    for key in ("v1 Top1", "v2 Top1", "v1 Top3", "v2 Top3", "v1 부착", "v2 부착"):
        vals = [row[key] for row in cases if row[key] != ""]
        print(key, sum(vals), "/", len(vals))
    audit = []
    for card in cards:
        cid = card["id"]
        if cid not in mapping or mapping[cid]["candidates"]:
            continue
        article = REVIEW.get(cid)
        label = "직접 관련 원문 대조" if article else "개별 판정 대기"
        unit = laws["law:02@20260302:" + article] if article else {}
        rank, value = "", ""
        if args.rank_dir and article:
            signature = hashlib.sha256(json.dumps(card, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            ranked = read(args.rank_dir / (signature + ".json"))
            rank = "10위 밖"
            for i, entry in enumerate(ranked, 1):
                if entry["id"] == unit["id"]:
                    rank, value = i, entry["score"]
                    break
        audit.append({"카드": cid, "제목": card["title"], "검토": label, "대조조항": unit.get("locator"),
                      "대조 원문ID": unit.get("id"), "재정렬 순위": rank, "재정렬 점수": value,
                      "기존 카드 자체 인용 수": len(card["laws"])})
    write_csv(args.output / "no-law-audit.csv", audit)
    print("추천 0개 카드", len(audit), dict(Counter(row["검토"] for row in audit)))


if __name__ == "__main__":
    main()
