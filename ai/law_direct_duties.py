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


def damaged_wiring(text):
    damaged = re.search(r"(?:절연)?피복.{0,8}(?:벗겨|벗어|손상|갈라|찢어)|(?:노출된|벗겨진)\s*(?:전선|도체)", text)
    return bool(damaged and re.search(r"전선|전원선|케이블|코드|배선|피복.{0,12}선", text)
                and not re.search(r"벗겨지지|손상(?:되지|이\s*없)|손상이?\s*없는|교체\s*완료|보수\s*완료", text))


def water_at_outlet(text):
    water = r"(?:물줄기|세척수|물청소|물(?:이|을))"
    outlet = r"(?:멀티탭|콘센트|플러그)"
    directed = re.search(water + r".{0,22}" + outlet + r"(?:\s*쪽|에|을|를|으로).{0,12}(?:향|닿|튀|뿌|젖)", text)
    splashed = re.search(outlet + r"(?:에|으로).{0,10}" + water + r".{0,6}(?:닿|튀|뿌|흘)", text)
    return bool((directed or splashed) and not re.search(r"향하지|닿지|튀지|뿌리지|반대\s*(?:쪽|방향)", text))


def reviewed_paragraphs(card):
    narrative = card["title"] + " " + card["text"]
    title = card["title"]
    if card.get("id") == "DAMAGED-WIRING":
        yield "accessible_damaged_wire", "art313:p1"
    if card.get("id") in {"OPS-03-H2", "OPS-07-H2"}:
        yield "unstable_work_platform", "art42:p1"
    if card.get("id") in {"FOOD-08-H1", "OPS-04-H1"}:
        yield "mixer_opening_contact", "art87:p9"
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
    # A splash alone does not establish a workplace handling large amounts of hot material.
    if card.get("id") in {"EDU-H06", "EDU-C3", "OPS-05-H1", "OPS-17-C1", "OPS-06-H1"}:
        yield "bulk_hot_splash", "art254:p1"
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
        # A dumbwaiter is not the lifting device on a food-processing machine.
        if card["id"] == "OPS-06-H4":
            original = [c for c in original if c["id"] != "law:02@20260302:art130:p2"]
            row.update(candidates=original, status="MATCH" if original else "NO_LAW")
        if card["id"] == "FOOD-08-H1":
            for candidate in original:
                if candidate["id"] == "law:02@20260302:art87:p8":
                    candidate["rule"] = "mixer_cover_open"
        if card["id"] == "OPS-07-H4":
            for candidate in original:
                if candidate["id"] == "law:02@20260302:art304:p1":
                    candidate["rule"] = "washing_outlet_breaker"
        if card["id"] == "FOOD-07-H3":
            for candidate in original:
                if candidate["id"] == "law:02@20260302:art20:p0":
                    candidate["rule"] = "carrier_underneath"
        if card["id"] == "FOOD-03-H1":
            for candidate in original:
                if candidate["id"] == "law:02@20260302:art30:p0":
                    candidate["rule"] = "open_stair_rail"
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
    bundle["reviewed_duty_version"] = 8
    return bundle

# Mixed cards also cover ordinary splashes, cleaning and idle equipment.
# Require independent evidence in the input before exposing these paragraphs.
INPUT_EVIDENCE = {
    "accessible_damaged_wire": (r"닿|접촉|만지|손이|통행|지나",),
    "unstable_work_platform": (r"발판", r"흔들|휘청|불안정|기울", r"그\s*위에서|발판\s*위에서|올라|딛고|밟고"),
    "mixer_cover_open": (r"반죽기|혼합기|혼화기|버무림기", r"가동\s*중|돌아가|회전\s*중|멈추기\s*전",
                         r"덮개.{0,10}(?:열고|연\s*채|열어|없|제거)"),
    "mixer_opening_contact": (r"반죽기|혼합기|혼화기",
                              r"회전\s*중|가동\s*중|돌아가|멈추기\s*전|멈추지\s*않",
                              r"(?:통\s*(?:벽|안쪽|안)|개구부|투입구).{0,18}(?:긁|넣|닿|접촉)"),
    "dumbwaiter_passenger": (r"덤웨이터|소형\s*화물용\s*(?:엘리베이터|승강기)|음식\s*운반용\s*승강기",
                            r"탑승(?:해|했|하였|합니|하여|한 채| 중)|(?:사람|직원|근로자)(?:이|가)?\s*(?:직접\s*)?타고"),
    "dumbwaiter_overload": (r"덤웨이터|승강기|엘리베이터", r"(?:하중|한도|용량).{0,10}(?:넘겨|넘겼|초과해|초과했|초과하여)|(?:짐|화물)을?\s*너무\s*많이\s*실|과적(?:했|해|하여)"),
    "carrier_underneath": (r"운반구|리프트", r"(?:바로\s*)?(?:밑|아래)(?:에서|에|로).{0,12}(?:들어|출입|있|작업)"),
    "open_stair_rail": (r"계단", r"개방|열린\s*측면|트인\s*측면", r"난간.{0,8}(?:없|파손|빠졌|떨어졌|미설치)"),
    "bulk_hot_splash": (r"다량(?:의)?\s*고열물|용광로|용선로|유리\s*용해로", r"비산|유출|튀어|튀었|튀는|쏟아"),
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
    r"(?:어요|습니다|다|음)?[.!。\s]*$"
)


def reported_fryer_fire(units):
    for unit in units:
        if unit["source"] in ("TEXT", "VOICE") and FRYER_FIRE_REPORT.search(unit["text"]):
            return unit["text"]
    return ""


def applicable_candidates(candidates, input_text):
    """Require the working conditions recorded for each conditional recommendation."""
    # Negated reported hazards must not inherit the positive example's citation.
    denied = set()
    if not damaged_wiring(input_text):
        denied.add("accessible_damaged_wire")
    if re.search(r"발판(?:의)?\s*끝|개구부|흔들리지|올라가지\s*않|올라서지\s*않|안정적", input_text):
        denied.add("unstable_work_platform")
    if re.search(r"멈춘\s*(?:후|뒤|다음)|정지한\s*(?:후|뒤)|바깥|외부만|넣지\s*않|긁지\s*않|닿지\s*않", input_text):
        denied.add("mixer_opening_contact")
    # A water jet aimed at a socket establishes the hazard, not the appliance
    # voltage or actual use in a wet location required by 304(1)(2).
    if water_at_outlet(input_text) and any(c.get("rule") == "washing_outlet_breaker" for c in candidates):
        wet_use = (re.search(r"습윤|물이\s*고인|물기\s*있는", input_text)
                   and re.search(r"저압|(?:110|220)\s*(?:V|볼트)", input_text, re.I)
                   and re.search(r"사용\s*중|사용하는|사용해|사용합|가동\s*중", input_text)
                   and not re.search(r"사용하지|가동하지|사용\s*중단", input_text))
        # Entries on the washing card concern grounding or a leakage breaker.
        candidates = [c for c in candidates if c.get("id") not in
                      {"law:02@20260302:art302:p1", "law:02@20260302:art304:p1"}
                      or (c.get("id") == "law:02@20260302:art304:p1" and wet_use)]

    if re.search(r"수리|조정|점검|탑승(?:하지|한 적.{0,2}없)|타지\s*않|훈련\s*예시|가정:", input_text):
        denied.add("dumbwaiter_passenger")
    if re.search(r"(?:넘|싣|초과하|과적하)지\s*(?:않|않게)|과적.{0,3}아니", input_text):
        denied.add("dumbwaiter_overload")
    if re.search(r"고열물.{0,10}(?:않|없)|튀지\s*않|훈련\s*예시|가정:", input_text):
        denied.add("bulk_hot_splash")
    if re.search(r"(?:물기|기름기).{0,4}없|미끄럽지\s*않", input_text) and not re.search(r"(?:기름|물)(?:이|을)\s*(?:고여|쏟|흘러)", input_text):
        denied.add("wet_workplace_floor")
    if any(c.get("rule") == "open_stair_rail" for c in candidates):
        height = re.search(r"(?:높이\s*)?(\d+(?:\.\d+)?)\s*(cm|센티미터|미터|m)(?![a-z])", input_text)
        if not height or float(height[1]) < (100 if height[2] in ("cm","센티미터") else 1):
            denied.add("open_stair_rail")
    if not object_fall_context(input_text):
        denied.add("falling_work_object")
    if re.search(r"(?:불.{0,5}붙은|화재가? 발생한) 적이? 없|발화하지 않", input_text):
        denied.add("fryer_oil_fire")
    if re.search(r"손.{0,5}(?:넣지 않|안 넣)|가동하지 않", input_text):
        denied.add("dough_mixer_in_motion")
    if re.search(r"(?:말려들|말려 들어가|끼이)지 않", input_text):
        denied.add("noodle_roller_entanglement")
    candidates = [c for c in candidates if c.get("id") not in DEFINITION_ONLY and c.get("rule") not in denied
                  if all(re.search(pattern, input_text) for pattern in INPUT_EVIDENCE.get(c.get("rule"), ()))]
    # After shutdown, a third party attempting to restart is the specific duty in §92(2).
    restart_duty = "law:02@20260302:art92:p2"
    if (any(c.get("id") == restart_duty for c in candidates)
            and re.search(r"청소|정비|점검|수리|교체|조정|급유", input_text)
            and re.search(r"(?:전원|스위치)(?:을|를)?\s*(?:끈|껐|차단한)|(?:정지|중지)시킨|멈춘", input_text)
            and re.search(r"(?:다른\s*(?:직원|사람|작업자)|동료)(?:이|가|는)?[^.!?]{0,18}"
                          r"(?:다시\s*(?:켰|켜려|켜려고|켭니)|재가동(?:했|하려|합니))", input_text)
            and not re.search(r"(?:청소|정비|점검|작업)(?:가|이|를|을)?\s*(?:끝|마친|완료)", input_text)):
        candidates.sort(key=lambda c: c.get("id") != restart_duty)
    if not any(c.get("rule") == "elevated_cleaning" for c in candidates):
        return candidates
    fall_work = re.search(r"올라|딛고|발판|추락|떨어|높은 곳|높은곳", input_text)
    air_problem = re.search(r"연기|조리흄|환기|배기 불량", input_text)
    if air_problem and not fall_work:
        return [c for c in candidates if c.get("rule") != "elevated_cleaning"]
    if fall_work and not air_problem:
        return [c for c in candidates if c["id"] != "law:02@20260302:art72:p0"]
    return candidates
