"""Reviewed card circumstances and paragraph references in the 2026-03-02 source edition.

These narrow rules operate on the curated card narrative, not on free-form user input.
A model score is unavailable for a rule-sourced recommendation.
"""
import re

from ai.facility_hazards import FACILITY_HAZARDS, stair_guard_missing
from ai.electrical_context import damaged_wiring, water_at_outlet


def storage_fall_exposure(text):
    return (re.search(r"선반|찬장|그릇장|보관대|수납장", text)
            and re.search(r"(?:아래|밑|하부|머리\s*위).{0,15}(?:통로|직원|작업자|사람)|(?:직원|작업자).{0,5}머리\s*위", text)
            and re.search(r"(?:도마|그릇|들통|용기|상자|박스|물건|냄비)(?:이|가|은|는)\s", text)
            and re.search(r"떨어(?:졌|질|지|져)|낙하", text)
            and not re.search(r"(?:작업자|직원|사람)(?:가|이).{0,8}떨어|떨어지지|떨어질.{0,6}(?:없|않)|낙하.{0,7}(?:없|않)|출입을?\s*통제", text))


def work_debris_exposure(text):
    return (re.search(r"철거|해체|고정\s*작업|하역|설치\s*작업|보수\s*작업", text)
            and re.search(r"나사|공구|드라이버|자재|적재물|버킷|부품", text)
            and re.search(r"아래|밑으로|바닥\s*작업자", text)
            and re.search(r"떨어(?:졌|질|지|져)|쏟아져|낙하", text)
            and not re.search(r"떨어지지|낙하.{0,7}(?:없|않)|출입.{0,6}(?:통제했|금지했)", text))


def object_fall_context(text):
    """Identify an exposed object and a mechanism that can dislodge it in one work unit."""
    if storage_fall_exposure(text) or work_debris_exposure(text):
        return True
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
    # A loose load moving towards a person differs from the operator falling off a cart.
    towards_worker = re.search(r"(?:직원|근로자|작업자|사람)\s*(?:쪽|위|에게|[을를]\s*향해)", text)
    unsecured = re.search(r"고정(?:되지|하지)\s*않|미고정|흔들|기울", text)
    falls = (re.search(r"떨어(?:진|질|졌|져)|낙하(?:한다|할|했)", text)
             and not re.search(r"떨어진\s*적.{0,3}없|낙하하지\s*않", text))
    from_storage = re.search(r"선반|찬장|(?:대차|수레|카트).{0,12}(?:위|싣|실린|적재)", text)
    return bool(stacked or edge or overhead or dropped or (from_storage and unsecured and falls and towards_worker))


_SMALL_FREIGHT_LIFT = re.compile(r"덤웨이터|소형\s*화물(?:용)?\s*(?:엘리베이터|승강기)|음식\s*운반용\s*승강기")
_MAINTENANCE_EXCEPTION = re.compile(r"수리|조정|점검")
_KG = re.compile(r"(\d+(?:\.\d+)?)\s*(?:kg|킬로그램|키로그램)", re.I)


def passenger_in_freight_lift(text):
    if not _SMALL_FREIGHT_LIFT.search(text):
        return False
    purpose = re.sub(r"(?:수리|조정|점검)(?:\s*작업)?(?:도|이|은|이랑)?\s*아닌", "", text)
    if _MAINTENANCE_EXCEPTION.search(purpose) or re.search(r"탑승.{0,6}(?:금지|않|계획|예정|교육)|타지\s*않|타고.{0,10}(?:계획|예정)|싣지\s*않|훈련|가정|예시", text):
        return False
    return bool(re.search(r"사람|직원|종업원|근로자|작업자|조리원|주방\s*보조|탑승", text)
                and re.search(r"탑승(?:해|했|하였|합니|하여|한| 중)|타고|몸을\s*싣고", text))


def freight_lift_overload(text):
    if not re.search(r"덤웨이터|승강기|엘리베이터|(?:화물|산업)\s*용\s*리프트", text):
        return False
    if re.search(r"초과하지|초과한\s*적.{0,4}없|넘지\s*않|과적하지|운행하지|사용하지|싣지\s*않|실은\s*적.{0,5}없|한도\s*이내|예시|훈련|가정|예정|계획", text):
        return False
    # Compare only the rated load immediately followed by an actual load in the same units.
    rating = re.search(r"(?:정격|적재|허용)\s*하중(?:이|은|은요)?\s*", text)
    if rating:
        weights = list(_KG.finditer(text, rating.end()))
        if len(weights) == 2 and weights[0].start() == rating.end():
            operating = re.search(r"싣고|실어|들어\s*올|올려.{0,5}작동", text[weights[1].end():])
            return bool(operating and float(weights[1][1]) > float(weights[0][1]))
    return bool(re.search(r"(?:하중|한도|용량).{0,10}(?:넘겨|넘겼|초과해|초과했|초과하여)|(?:짐|화물)을?\s*너무\s*많이\s*실|과적(?:했|해|하여)", text))


def exposed_mixer_opening(text):
    if not re.search(r"혼합기|반죽기|혼화기|분쇄기", text) or not re.search(r"(?:투입|개구|입)구|개구부", text):
        return False
    return bool(re.search(r"운전\s*중|가동\s*중|회전\s*중|움직이는\s*날", text)
                and re.search(r"손.{0,16}(?:들어|넣|닿)", text)
                and re.search(r"(?:덮개|방호물|울).{0,12}(?:없|설치하지\s*않|미설치)", text)
                and not re.search(r"닿지|들어가지|넣지|넣을\s*수\s*없|멈춘|정지한|없지\s*않|예시|가정", text))


def equipment_observations(text):
    cards = {}
    if passenger_in_freight_lift(text):
        cards["FOOD-07-C1"] = "음식운반용 승강기에 사람이 탑승하여 이동"
    if freight_lift_overload(text):
        cards["FOOD-07-H2"] = "적재하중 미준수 운반구 과적"
    if exposed_mixer_opening(text):
        cards["FOOD-08-H1"] = "원료 투입구 덮개를 연 상태에서 작업"
    return cards


def reviewed_paragraphs(card):
    narrative = card["title"] + " " + card["text"]
    title = card["title"]
    if card.get("id") in FACILITY_HAZARDS:
        yield card["id"], FACILITY_HAZARDS[card["id"]].paragraph
        return
    if card.get("id") == "DAMAGED-WIRING":
        yield "accessible_damaged_wire", "art313:p1"
    if card.get("id") in {"OPS-03-H2", "OPS-07-H2"}:
        yield "unstable_work_platform", "art42:p1"
    if card.get("id") in {"FOOD-08-H1", "OPS-04-H1"}:
        yield "mixer_opening_contact", "art87:p9"
    if card.get("id") == "KITCHEN-FALLING-OBJECT":
        yield "falling_work_object", "art14:p2"
        yield "overhead_stored_object", "art14:p1"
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
        # Dedicated facility cards have a single reviewed paragraph for the observed hazard.
        original = [] if card["id"] in FACILITY_HAZARDS else row["candidates"]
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
    bundle["reviewed_duty_version"] = 11
    return bundle

# Mixed cards also cover ordinary splashes, cleaning and idle equipment.
# Require independent evidence in the input before exposing these paragraphs.
INPUT_EVIDENCE = {
    "accessible_damaged_wire": (r"닿|접촉|만지|만질|손으로.{0,6}잡|손이|통행|지나|(?:전선|케이블|배선)(?:을|를)?\s*(?:잡을|쥘)\s*수\s*있|(?:전선|케이블|배선)(?:을|를)?\s*(?:잡았|잡아|잡는|쥐었)",),
    "unstable_work_platform": (r"발판", r"흔들|휘청|불안정|기울", r"그\s*위에서|발판\s*위에서|올라|딛고|밟고"),
    "mixer_cover_open": (r"반죽기|혼합기|혼화기|버무림기", r"가동\s*중|돌아가|회전\s*중|멈추기\s*전",
                         r"덮개.{0,10}(?:열고|연\s*채|열어|없|제거)"),
    "mixer_opening_contact": (r"반죽기|혼합기|혼화기",
                              r"회전\s*중|가동\s*중|돌아가|멈추기\s*전|멈추지\s*않",
                              r"(?:통\s*(?:벽|안쪽|안)|개구부|투입구).{0,18}(?:긁|넣|닿|접촉)"),
    "carrier_underneath": (r"운반구|리프트", r"(?:바로\s*)?(?:밑|아래)(?:에서|에|로).{0,12}(?:들어|출입|있|작업)"),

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


# These are complete statements about a communication or a schedule. A bare
# word such as "교육" or "계획" can also occur in an actual incident report.
_TIME = r"(?:(?:다음|이번|지난)\s*(?:주|달)(?:에)?\s+|(?:오늘|내일|어제)\s+)?"
_TOPIC = r"(?:(?!\S*(?:다가|는데|면서|져|새서|되어|해서|어서|아서|났고)\s)[가-힣A-Za-z0-9·-]+\s+){0,2}"
_STAFF = r"(?:(?:새로\s*온|처음\s*온|신입|새)\s*)?(?:직원|작업자|근로자)(?:들)?에게\s+"
_ADMIN_ACTION = r"(?:한다|했다|합니다|했습니다|해요|했어요)"
_COMMUNICATION_ONLY = tuple(re.compile(pattern) for pattern in (
    _TIME + _TOPIC + r"(?:교육|훈련|점검|회의)\s*(?:일정|시간|날짜)(?:을|를)?\s*"
    r"(?:논의|공유|협의|조율)" + _ADMIN_ACTION,
    _TIME + _TOPIC + r"(?:회의\s*(?:참석\s*)?시간|운행\s*일정|청소\s*당번)(?:을|를)?\s*(?:정했다|정리했다|공유했다)",
    _TOPIC + r"(?:의견|제안)(?:을|를)?\s*" + _TIME + r"(?:적|쓰|내)겠다고\s*했다",
    _TOPIC + r"(?:회의|교육)(?:에서|에)\s*\S+(?:라는|이란)\s*(?:단어|표현)(?:가|이)\s*나왔다",
    _TOPIC + r"(?:사용|운행|가동)\s*여부(?:는|를)?\s*(?:아직\s*)?(?:듣지|확인하지)\s*못했다",
    _TOPIC + r"(?:정리|청소)\s*(?:방법|순서)(?:을|를)?\s*(?:다음\s*)?회의에서\s*정한다",
    _TOPIC + r"(?:안내문|포스터)(?:을|를)?\s*붙일\s*(?:계획|예정)이다",
    _TOPIC + r"(?:안전\s*)?(?:영상|동영상)(?:을|를)?\s*재생할\s*(?:계획|예정)이다",
    _TOPIC + r"(?:사진|그림)(?:을|를)?\s*(?:보고\s*제목을\s*적었다|교육\s*자료에\s*넣었다)",
    _TOPIC + r"파일\s*(?:이름|명칭)(?:을|를)?\s*(?:바꿨다|변경했다)",
    _TOPIC + r"(?:안전|교육)에\s*(?:관한|대한)\s*(?:책|교재)(?:을|를)?\s*주문했다",
    _TOPIC + r"(?:점검|교육|훈련|회의)(?:을|를)?\s*(?:달력|일정표)에\s*(?:표시|기록)" + _ADMIN_ACTION,
    _TOPIC + r"(?:위치|장소)(?:를|을)?\s*" + _STAFF + r"알려\s*(?:줬다|주었다|줬어요|주었습니다)",
    r"(?:일하기\s*편하도록\s+)?" + _TOPIC + r"(?:위치|배치|장소)(?:를|을)?\s*(?:논의|협의)" + _ADMIN_ACTION,
    _TOPIC + r"(?:정리|청소|준비)하는\s*(?:순서|절차)(?:를|을)?\s*(?:메모|기록)" + _ADMIN_ACTION,
    _STAFF + r"(?:주방|매장|창고|현장|작업장)(?:을|를)\s*(?:안내|소개)" + _ADMIN_ACTION,
    _TOPIC + r"(?:작업|절차|장비|설비)(?:에\s*(?:관해|대해)|의)?\s*(?:더\s+)?"
    r"설명을?\s*듣고\s*싶(?:다|어요|습니다)",
    r"(?:불이?\s*(?:난다면|나면)|(?:화재|사고)가?\s*발생(?:한다면|하면))\s*"
    r"(?:어떻게\s*(?:할지|대응할지)|대응\s*방법을?)\s*(?:토론|논의)(?:만)?\s*" + _ADMIN_ACTION,
))


# Match whole statements. Merely mentioning a photo or a manual does not
# invalidate a worker's separate observation of a hazard.
_DRAWING = r"(?:평면도|배치도|설계도면|설계도|도면)"
_MANUAL = r"(?:설명서|매뉴얼|안내서|교재|교육\s*자료)"
_MEDIA = r"(?:사진|영상|이미지|그림)"
_UNKNOWN = (
    r"(?:(?:알|확인할|판단할|판별할)\s*(?:수|수가)\s*없(?:다|어요|습니다|음|지만)|"
    r"(?:확인|판단|판독)(?:이|은)?\s*(?:어렵(?:다|습니다)|어려워요|불가(?:하다|합니다)?))"
)
_NAME = r"(?:이름|명칭|위치|배치)"
_EXAMPLE = r"(?:예시|예제|견본|샘플)(?:일\s*뿐)?(?:이다|다|입니다|예요|에요|[이]?지만)"
_REFERENCE_ONLY = tuple(re.compile(pattern) for pattern in (
    _TOPIC + _DRAWING + r"에(?:는)?\s*" + _TOPIC + _NAME + r"(?:을|를|만)?\s*"
    r"(?:적었(?:다|어요|습니다|지만)|(?:기록|표기|기입|표시)(?:했지만|" + _ADMIN_ACTION + r"))",
    _TOPIC + _MEDIA + r"(?:은|는|이|가)?\s*(?:제품\s*|사용\s*)?" + _MANUAL
    + r"(?:에(?:서)?|의)\s*(?:(?:있던|나온|나오는|실린|가져온)\s*)?" + _EXAMPLE,
    _TOPIC + _MANUAL + r"(?:에|의)\s*(?:(?:실린|나온|있는)\s*)?" + _TOPIC
    + _MEDIA + r"(?:은|는|이|가)?\s*" + _EXAMPLE,
    _TOPIC + r"(?:제품\s*|사용\s*)?" + _MANUAL + r"(?:의|에\s*(?:실린|나온))?\s*" + _EXAMPLE,
    _TOPIC + r"(?:(?:상태|여부)(?:는|를|가)?\s*)?(?:(?:찍힌|촬영된|첨부된)\s*)?"
    + _MEDIA + r"(?:만으로(?:는)?|만\s*(?:봐서는|보고(?:는)?))\s*" + _TOPIC
    + r"(?:(?:상태|여부)(?:를|는|가)?\s*)?" + _UNKNOWN,
))


# Only plain housekeeping pledges, movement reminders and generic readiness
# checks qualify. In particular, checking a named safeguard is not generic.
_ROUTINE_START = (r"(?:(?:오늘|내일|평소)(?:은|는|에)?\s+|"
                  r"(?:점심(?:시간)?|영업|근무|작업|조리|개점|마감)\s*(?:시작\s*)?(?:전|후)(?:에|에는)?\s+)?")
_WALK_AREA = r"(?:(?:복도|통로|매장|주방|작업장)(?:에서(?:는)?|에서는|를|에선)\s+)?"
_ROUTINE_END = r"(?:한다|했다|합니다|했습니다|해요|했어요|하지만|했지만|했고|했는데|했더니)"
_GENERAL_ONLY = tuple(re.compile(pattern) for pattern in (
    r"(?:작업할\s*때\s*)?(?:서로\s*)?부딪히지\s*않게\s*조심한다",
    r"(?:직원끼리\s*)?위험하면\s*알려\s*주기로\s*했다",
    _ROUTINE_START + r"(?:정리\s*정돈|청결|안전|정돈)(?:에|에도)\s*(?:더\s*)?"
    r"신경(?:을)?\s*(?:쓴다|썼다|씁니다|써요|썼어요|쓰겠다|쓰겠습니다|쓰지만|썼지만|썼는데)",
    _ROUTINE_START + _WALK_AREA + r"(?:천천히|조심해서|안전하게)\s*(?:걷|걸어가|다니|이동하)자"
    r"(?:고\s*(?:했(?:다|어요|습니다|지만|는데)|말" + _ROUTINE_END + r")|는\s*"
    r"(?:이야기|얘기|말|안내)(?:를|을)?\s*" + _ROUTINE_END + r")?",
    _ROUTINE_START + r"(?:작업\s*|영업\s*|조리\s*)?(?:준비\s*상태|준비\s*상황|전반적인\s*상태)"
    r"(?:를|만)?\s*(?:한\s*번\s*)?(?:확인|점검)(?:" + _ROUTINE_END + r"|해\s*보니)",
))
_NO_FIELD_OBSERVATION = _REFERENCE_ONLY + _COMMUNICATION_ONLY + _GENERAL_ONLY


# Document handling and uncertainty are properties of a statement, not of a machine.
_RECORD_SUBJECT = re.compile(
    r"가격표|간식\s*주문|영수증|견적서|거래명세서|자산\s*대장|주문\s*번호|송장\s*번호|수신인|"
    r"메뉴(?:판|\s*이름)|파일|서명란|아이콘|일러스트|포스터|문구|메일|회의록|"
    r"(?:설명서|교재).{0,8}(?:표지|색)|명단|근무표|예약\s*인원|안전교육|메뉴에")
_RECORD_TASK = re.compile(
    r"편집|수정|정정|인쇄|색상|색이|투표|번역|정리|단가|수량|번호.{0,9}같|"
    r"옮겨\s*(?:썼|적)|제목.{0,8}바|배경|글자|맞춤법|조회|기록을?\s*찾|재생\s*시간|폭을?\s*늘|회의|대조")
_UNKNOWN_OBSERVATION = re.compile(
    r"(?:사진|화면|자료|안내서|그림|제조\s*연도|작업\s*상태).{0,65}"
    r"(?:알\s*수\s*없|구분할\s*수\s*없|확인하지\s*않|말하지\s*않|판단할\s*수\s*없)"
    r"(?:았|었)?(?:다|습니다|어요|음)?$")
_REFERENCE_REPORT = re.compile(
    r"(?:예시|교재|훈련|가상).{0,50}(?:현장|매장|작업).{0,12}(?:기록|사진).{0,6}(?:비어|없)")
# A file's presentation or metadata gives no evidence about conditions at the site.
_MEDIA_METADATA = re.compile(
    r"(?:견적서|문서|안내문|스티커|사진|영상|파일|메일).{0,45}"
    r"(?:오타|글꼴|서체|촬영\s*(?:날짜|일시|시각)|재생\s*(?:속도|시간))"
    r"(?:만|을|를|의)?\s*(?:(?:메일|문자)로\s*)?"
    r"(?:고쳤|골랐|회신했|변경했|수정했|바꾸었|바꿨|알렸|전달했)(?:다|습니다|어요)$")
_UNVERIFIED_REFERENCE = re.compile(
    r"(?:견적서|문서|도면|예시|그림|사진|영상|교재).{0,55}(?:현장|실제\s*작업|우리\s*매장)"
    r".{0,25}(?:(?:기록|보고)되지\s*않(?:았|는)|보고된\s*내용(?:은|이)?\s*없|확인할\s*수\s*없)"
    r"(?:다|습니다|어요|음)$")
_RECORD_END = re.compile(
    r"(?:했다|했어요|했습니다|놓았다|두었다|썼다|늘렸다|줄였다|보았다|골랐다|"
    r"바꾸었다|바꿨다|고쳤다|었다|찾았다|세었다|문의가 들어왔다|요청이다|이었다)$")
# An administrative action can be recorded alongside a real incident.
_FIELD_EVENT = re.compile(
    r"미끄러(?:졌|진|져)|넘어졌|감전(?:됐|되었)|찢어져|피복.{0,6}벗겨|"
    r"분출|떨어졌|추락했|불이\s*붙|끼였|끼어|노출(?:돼|된|되어)|불티.{0,9}튀|"
    r"(?:덮개|난간|안전망|방호망).{0,6}(?:없|파손)|대피.{0,5}(?:불가|막혀)")
_MIXED_CLAUSE = re.compile(r"[,;，]|지만\s|(?:했고|했고요|했는데|했더니|보니|더니)\s")


def lacks_field_observation(text):
    statement = text.strip().rstrip(".!?。").rstrip()
    if any(pattern.fullmatch(statement) for pattern in _NO_FIELD_OBSERVATION):
        return True
    if _MIXED_CLAUSE.search(statement) or _FIELD_EVENT.search(statement):
        return False
    return bool(_UNKNOWN_OBSERVATION.search(statement)
                or _REFERENCE_REPORT.search(statement)
                or _MEDIA_METADATA.search(statement)
                or _UNVERIFIED_REFERENCE.search(statement)
                or (_RECORD_SUBJECT.search(statement) and _RECORD_TASK.search(statement)
                    and _RECORD_END.search(statement)))


def applicable_candidates(candidates, input_text):
    """Require the working conditions recorded for each conditional recommendation."""
    if lacks_field_observation(input_text):
        return []
    # Negated reported hazards must not inherit the positive example's citation.
    denied = {c["rule"] for c in candidates if c.get("rule") in FACILITY_HAZARDS
              and not FACILITY_HAZARDS[c["rule"]].supports_law(input_text)}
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

    if not passenger_in_freight_lift(input_text):
        denied.add("dumbwaiter_passenger")
    if not freight_lift_overload(input_text):
        denied.add("dumbwaiter_overload")
    if re.search(r"고열물.{0,10}(?:않|없)|튀지\s*않|훈련\s*예시|가정:", input_text):
        denied.add("bulk_hot_splash")
    if re.search(r"(?:물기|기름기).{0,4}없|미끄럽지\s*않", input_text) and not re.search(r"(?:기름|물)(?:이|을)\s*(?:고여|쏟|흘러)", input_text):
        denied.add("wet_workplace_floor")
    if not stair_guard_missing(input_text):
        denied.add("open_stair_rail")
    if not object_fall_context(input_text):
        denied.add("falling_work_object")
    overhead_storage = storage_fall_exposure(input_text) or (object_fall_context(input_text)
                        and re.search(r"선반|찬장|보관대", input_text)
                        and re.search(r"(?:아래|밑|하부).{0,8}(?:사람|작업자|직원|근로자|통로)", input_text)
                        and not re.search(r"운반|작업으로|꺼내|옮기|하역", input_text))
    if overhead_storage:
        candidates = sorted(candidates, key=lambda c: c.get("rule") != "overhead_stored_object")
    else:
        denied.add("overhead_stored_object")
    # Fire reports qualify the incident card only. Extinguisher suitability
    # is an independent recommendation on the equipment card.
    if NON_INCIDENT_FIRE.search(input_text) or non_incident_fryer_fire(input_text):
        denied.add("fryer_oil_fire")
    if re.search(r"손.{0,5}(?:넣지 않|안 넣)|가동하지 않", input_text):
        denied.add("dough_mixer_in_motion")
    if re.search(r"(?:말려들|말려 들어가|끼이)지 않", input_text):
        denied.add("noodle_roller_entanglement")
    candidates = [c for c in candidates if c.get("id") not in DEFINITION_ONLY and c.get("rule") not in denied
                  if ((c.get("rule") == "mixer_opening_contact" and exposed_mixer_opening(input_text))
                      or all(re.search(pattern, input_text) for pattern in INPUT_EVIDENCE.get(c.get("rule"), ())))]
    # Removing debris by hand on a moving conveyor is machine servicing.
    if (re.search(r"컨베이어|콘베이어|컨베어", input_text)
            and re.search(r"가동\s*중|운전\s*중|작동\s*중|움직이는|돌아가는", input_text)
            and re.search(r"이물질|잔여물|찌꺼기", input_text)
            and re.search(r"손(?:으로|을\s*넣어).{0,10}(?:제거|빼|치우|꺼내)", input_text)
            and not re.search(r"정지한\s*(?:뒤|후)|멈춘\s*(?:뒤|후)|제거하지|빼지\s*않", input_text)):
        candidates.sort(key=lambda c: c.get("id") != "law:02@20260302:art92:p1")
    # After shutdown, a third party attempting to restart is the specific duty in §92(2).
    restart_duty = "law:02@20260302:art92:p2"
    if (any(c.get("id") == restart_duty for c in candidates)
            and re.search(r"청소|정비|점검|수리|교체|조정|급유", input_text)
            and re.search(r"(?:전원|스위치)(?:을|를)?\s*(?:끈|껐|차단한)|(?:정지|중지)시킨|멈춘", input_text)
            and re.search(r"(?:다른\s*(?:직원|사람|작업자)|동료)(?:이|가|는)?[^.!?]{0,18}"
                          r"(?:다시\s*(?:켰|켜려|켜려고|켭니)|재가동(?:했|하려|합니))", input_text)
            and not re.search(r"(?:청소|정비|점검|작업)(?:가|이|를|을)?\s*(?:끝|마친|완료)", input_text)):
        candidates.sort(key=lambda c: c.get("id") != restart_duty)
    # A missing start-switch safeguard is a separate servicing concern from stopping rotation.
    if (re.search(r"청소|정비|점검|수리|교체|조정|급유", input_text)
            and re.search(r"기동|스위치|시동장치", input_text)
            and re.search(r"잠금.{0,14}표지.{0,5}(?:없|미설치)|표지.{0,14}잠금.{0,5}(?:없|미설치)", input_text)
            and not re.search(r"가동\s*중|회전\s*중|멈추지|없지\s*않|(?:작업|청소).{0,4}완료", input_text)):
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
