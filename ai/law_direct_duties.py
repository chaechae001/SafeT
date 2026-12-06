"""Reviewed card circumstances and paragraph references in the 2026-03-02 source edition.

These narrow rules operate on the curated card narrative, not on free-form user input.
A model score is unavailable for a rule-sourced recommendation.
"""
import re


def reviewed_paragraphs(card):
    narrative = card["title"] + " " + card["text"]
    title = card["title"]
    if (re.search(r"바닥|물기|미끄러", title) and "바닥" in narrative and ("미끄" in narrative or "넘어" in narrative)
            and re.search(r"물기|기름기|젖은|고인 물|고여있는 물|물이 고", narrative)):
        yield "wet_workplace_floor", "art3:p1"
    if ("청소" in title and re.search(r"혼합기|육절기|기계|조리기구", title)
            and re.search(r"끼임|끼이|절단|회전 원형 칼날|기계 미정지", narrative)):
        yield "powered_machine_cleaning", "art92:p1"
    if (re.search(r"덤웨이터|소형화물용 엘리베이터|음식운반용 승강기", narrative)
            and re.search(r"사람이 탑승|탑승하여|탑승해", narrative)
            and not re.search(r"수리|조정|점검", narrative)):
        yield "dumbwaiter_passenger", "art86:p6"

    if ("적재하중" in title and "넘겨" in narrative
            and re.search(r"덤웨이터|음식\s*운반용 승강기", card.get("section", ""))):
        # Article 133 explicitly excludes elevators. Article 135 addresses overload.
        yield "dumbwaiter_overload", "art135:p0"

    if "통로" in title and "장애물" in title and re.search(r"걸려|넘어", narrative):
        yield "obstructed_passage", "art22:p1"
    if "가스" in title and re.search(r"누출", narrative) and "폭발" in title:
        yield "flammable_gas_explosion", "art232:p1"
    if re.search(r"딛고|올라서|올라가", title) and "청소" in title and "떨어" in narrative:
        yield "elevated_cleaning", "art42:p1"
    if ("혼자" in title and re.search(r"들어|옮기", title)
            and "중량물" in narrative and re.search(r"허리|어깨", narrative)):
        yield "heavy_manual_lifting", "art663:p0"
    if "소화기" in title and "미비치" in title and "식용유" in narrative:
        # Suitability of extinguishing equipment; this provision does not specify a K rating.
        yield "suitable_extinguishing_equipment", "art243:p2"
        yield "extinguishing_equipment", "art243:p1"


def apply_reviewed_duties(bundle, cards, units):
    """Merge applicable official paragraphs into the precomputed shortlist, preserving alternatives."""
    by_id = {unit["id"]: unit for unit in units
             if not unit["effective_from"] or unit["effective_from"] <= bundle["as_of"]}
    for card in cards:
        row = bundle["cards"].get(card["id"])
        if row is None:
            continue
        original = row["candidates"]
        direct = []
        for rule, paragraph in reviewed_paragraphs(card):
            # A new edition must be reviewed before the old mapping is transferred.
            unit = by_id.get("law:02@20260302:" + paragraph)
            if unit is None:
                continue
            direct.append(dict(id=unit["id"], article_title=unit["article_title"],
                               summary=unit["quote"], score=None, source="reviewed_duty", rule=rule))
        if direct:
            ids = {candidate["id"] for candidate in direct}
            narrative = card["title"] + " " + card["text"]
            # Secondary suggestions must meet equipment-specific applicability too.
            required_equipment = {
                "law:02@20260302:art249:p0": ("용융고열물",),
                "law:02@20260302:art111:p0": ("원심기", "분쇄기", "혼합기", "분말기"),
            }
            alternatives = []
            for candidate in original:
                required = required_equipment.get(candidate["id"])
                if candidate["id"] not in ids and (not required or any(t in narrative for t in required)):
                    alternatives.append(candidate)
            row.update(status="MATCH", candidates=(direct + alternatives)[:3])
    bundle["reviewed_duty_version"] = 3
    return bundle

def applicable_candidates(candidates, input_text):
    """Separate fall exposure from ventilation failure on a combined hood card."""
    if not any(c.get("rule") == "elevated_cleaning" for c in candidates):
        return candidates
    fall_work = re.search(r"올라|딛고|발판|추락|떨어|높은 곳|높은곳", input_text)
    air_problem = re.search(r"연기|조리흄|환기|배기 불량", input_text)
    if air_problem and not fall_work:
        return [c for c in candidates if c.get("rule") != "elevated_cleaning"]
    if fall_work and not air_problem:
        return [c for c in candidates if c["id"] != "law:02@20260302:art72:p0"]
    return candidates
