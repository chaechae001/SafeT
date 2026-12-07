"""Reviewed card circumstances and paragraph references in the 2026-03-02 source edition.

These narrow rules operate on the curated card narrative, not on free-form user input.
A model score is unavailable for a rule-sourced recommendation.
"""
import re


def object_fall_context(text):
    """Identify an exposed object and a mechanism that can dislodge it in one work unit."""
    if not re.search(r"상자|박스|용기|대야|그릇|냄비|식판|쟁반|프라이팬|후라이팬|팬(?:이|을|\s)", text):
        return False
    if re.search(r"(?:흔들리|떨어지|움직이|밀리)지\s*않|(?:낙하|떨어질)\s*위험(?:이|은)?\s*없", text):
        return False
    if re.search(r"(?:상자|박스|용기)(?:를|을)?\s*(?:딛|밟)|(?:올라서|올라섰|발판으로)", text):
        return False
    stacked = re.search(r"쌓|겹쳐|포개", text) and re.search(r"흔들|움직|기울|쏠리|무너|빠지", text)
    edge = re.search(r"가장자리|모서리|끝에", text) and re.search(r"걸쳐|걸치|떨어|기울|미끄러", text)
    overhead = (re.search(r"선반|찬장", text) and re.search(r"머리\s*위|어깨\s*(?:위|높이)|높은", text)
                and re.search(r"꺼내|꺼낼|내리|내릴", text) and re.search(r"보이지\s*않|안\s*보|흔들|떨어", text))
    dropped = re.search(r"(?:손잡이|물건|상자|박스|용기|대야|그릇|냄비|팬).{0,12}(?:빠져|빠지면서|놓쳐|미끄러져).{0,12}떨어", text)
    return bool(stacked or edge or overhead or dropped)


def reviewed_paragraphs(card):
    narrative = card["title"] + " " + card["text"]
    title = card["title"]
    if card.get("id") == "KITCHEN-FALLING-OBJECT":
        yield "falling_work_object", "art14:p2"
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

    if (("튀김기" in title and "폭발" in title and "기름" in narrative)
            or "식용유에 착화되어 화재 발생" in title):
        yield "fryer_oil_fire", "art243:p2"
    if "반죽기" in title and "끼임" in title:
        yield "dough_mixer_in_motion", "art87:p8"
    if "제면기" in title and "롤" in title and "말림" in title:
        yield "noodle_roller_entanglement", "art87:p1"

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
        if card["id"] == "FOOD-11-H3":
            # This card describes a storage shelf. Article 87(6) concerns a turning lathe.
            original = [c for c in original if c["id"] != "law:02@20260302:art87:p6"]
            row.update(candidates=original, status="MATCH" if original else "NO_LAW")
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
    bundle["reviewed_duty_version"] = 6
    return bundle

# Mixed cards also cover ordinary splashes, cleaning and idle equipment.
# Require independent evidence in the input before exposing these paragraphs.
INPUT_EVIDENCE = {
    "fryer_oil_fire": (r"튀김|식용유|기름", r"불(?:이|을)?\s*(?:붙었|붙은|났|나서)|발화|화재(?:가)?\s*(?:발생|났)"),
    "dough_mixer_in_motion": (r"반죽기|혼합기|혼화기", r"돌아가는|회전\s*중|가동\s*중|작동\s*중", r"손(?:가락)?(?:을|이|으로)?\s*(?:넣|닿|끼)|접촉|끼임|말려"),
    "noodle_roller_entanglement": (r"제면기|국수\s*기계", r"롤|회전축", r"말려|말림|끼일|끼임|끼었|끼였"),
}


# In this edition both paragraphs define equipment classes, without a duty.
DEFINITION_ONLY = {"law:02@20260302:art132:p1", "law:02@20260302:art132:p2"}


# Only an observed fire explicitly located in fryer oil can supply evidence to
# a machine-only row. Do not borrow a fire elsewhere in the kitchen.
FRYER_FIRE_REPORT = re.compile(
    r"(?:튀김기(?:의|에\s*있는)?\s*(?:식용유|기름)|튀김유)(?:에서|에|가|이)?\s*"
    r"(?:불이?\s*(?:붙었|났)|화재가?\s*발생했|발화했)"
    # A completed response may follow the ignition in the same report.
    r"(?:는데[,]?\s*(?:(?:바로|즉시|곧바로)\s*)?(?:불(?:을)?\s*)?(?:껐|진화했))?"
    r"(?:어요|습니다|다|음)?[.!。\s]*$"
)


# Explicit non-incident framing applies to the whole input sentence, including
# clauses split by the tokenizer. Avoid treating a word such as 가정용 as 가정.
NON_INCIDENT_FIRE = re.compile(
    r"훈련|모의\s*(?:상황|화재|실습)|시뮬레이션|예시|예문|만약|가령|"
    r"가정(?:하|한|해|했|입|이라|이면|\s*[:：]|(?=\s|$))|"
    r"(?:불.{0,6}붙은|화재가?\s*발생한)\s*적[이은]?\s*없|"
    r"(?:붙|나|발화하|발생하)지\s*않"
)


def non_incident_fryer_fire(sentence):
    return (re.search(r"튀김기|튀김유", sentence) and re.search(r"불|화재|발화", sentence)
            and (NON_INCIDENT_FIRE.search(sentence)
                 or re.search(r"붙으면|붙을\s*(?:경우|수)|난다면|난다고\s*가정", sentence)))


def fryer_fire_evidence(units):
    # An actual report takes precedence over an unrelated drill in another unit.
    withheld = ""
    for unit in units:
        sentence = unit.get("from_text") or unit["text"]
        if unit["source"] not in ("TEXT", "VOICE"):
            continue
        if non_incident_fryer_fire(sentence):
            withheld = sentence
        elif FRYER_FIRE_REPORT.search(sentence):
            return sentence
    return withheld


def applicable_candidates(candidates, input_text):
    """Require the working conditions recorded for each conditional recommendation."""
    # Negated reported hazards must not inherit the positive example's citation.
    denied = set()
    if not object_fall_context(input_text):
        denied.add("falling_work_object")
    # Fire reports qualify the incident card only. Extinguisher suitability
    # is an independent recommendation on the equipment card.
    if NON_INCIDENT_FIRE.search(input_text) or non_incident_fryer_fire(input_text):
        denied.add("fryer_oil_fire")
    if re.search(r"손.{0,5}(?:넣지 않|안 넣)|가동하지 않", input_text):
        denied.add("dough_mixer_in_motion")
    if re.search(r"(?:말려들|말려 들어가|끼이)지 않", input_text):
        denied.add("noodle_roller_entanglement")
    candidates = [c for c in candidates if c.get("id") not in DEFINITION_ONLY and c.get("rule") not in denied
                  if all(re.search(pattern, input_text) for pattern in INPUT_EVIDENCE.get(c.get("rule"), ()))]
    if not any(c.get("rule") == "elevated_cleaning" for c in candidates):
        return candidates
    fall_work = re.search(r"올라|딛고|발판|추락|떨어|높은 곳|높은곳", input_text)
    air_problem = re.search(r"연기|조리흄|환기|배기 불량", input_text)
    if air_problem and not fall_work:
        return [c for c in candidates if c.get("rule") != "elevated_cleaning"]
    if fall_work and not air_problem:
        return [c for c in candidates if c["id"] != "law:02@20260302:art72:p0"]
    return candidates
