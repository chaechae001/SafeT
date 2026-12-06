"""Validate jurisdiction and task-specific wording before publishing offline recommendations."""
import json
from pathlib import Path

from ai.law_direct_duties import DEFINITION_ONLY
from ai.risk_law_search.engine import exclusion_reason, Engine

TOPICS = Path(__file__).parent / "risk_law_search/risk_topics.json"


def apply_scope(bundle, cards):
    rules = json.loads(TOPICS.read_text(encoding="utf8"))["exclude"]
    # Only use evidence of the activity in the card, never the text of the suggested law.
    required = {
        "용접": ("용접", "용단"), "불활성기체": ("불활성", "질소", "아르곤"),
        "특수형태근로종사자": ("특수형태근로종사자",),
        "건설공사": ("건설공사", "건설현장"), "강관비계": ("비계",),
        "굴착": ("굴착",), "벌목": ("벌목",), "철도차량": ("철도",),
    }
    by_id = {c["id"]: c for c in cards}
    for key, row in bundle["cards"].items():
        card = by_id[key]
        context = " ".join([card["title"], card["text"], *card["machine_names"]])
        keep = []
        for candidate in row["candidates"]:
            if candidate["id"] in DEFINITION_ONLY:
                continue
            title = candidate["article_title"]
            if exclusion_reason(title, context, rules) or Engine.vehicle_scope_mismatch(title, context):
                continue
            if any(term in title and not any(w in context for w in conditions)
                   for term, conditions in required.items()):
                continue
            keep.append(candidate)
        row.update(candidates=keep, status="MATCH" if keep else "NO_LAW")
    bundle["scope_policy"] = "direct-duty-v1"
    return bundle
