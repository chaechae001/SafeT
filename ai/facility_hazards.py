"""Evidence required to suggest facility-specific cards and their law paragraphs."""
import re
from dataclasses import dataclass
from collections.abc import Callable


@dataclass(frozen=True)
class FacilityHazard:
    paragraph: str
    search_terms: str
    required: tuple[str, ...]
    excluded: str
    height_test: Callable[[str], bool] | None = None

    law_evidence: str | None = None

    def supports_law(self, text):
        return self.matches(text) and (self.law_evidence is None or re.search(self.law_evidence, text) is not None)

    def matches(self, text):
        return (all(re.search(cue, text) for cue in self.required)
                and not re.search(self.excluded, text)
                and not UNCERTAIN.search(text)
                and (self.height_test is None or self.height_test(text)))


UNCERTAIN = re.compile(r"알\s*수\s*없|여부.{0,8}(?:미확인|불명|모르)|(?:예시|예제)(?:이다|다|입니다)|인지\s*(?:모르|확인)|없다면|없을\s*경우|가정(?:한|하|해)")

_HEIGHT = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(센티미터|미터|cm|m)(?![a-z])", re.I)


def single_height_m(text):
    """Do not infer the relevant height when several dimensions are reported."""
    values = list(_HEIGHT.finditer(text))
    if len(values) != 1:
        return None
    measurement = values[0]
    if re.match(r"\s*(?:미만|이상|이하|초과|안팎|정도|[~～])", text[measurement.end():]):
        return None
    value, unit = measurement.groups()
    return float(value) / (100 if unit.lower() in ("cm", "센티미터") else 1)


def passage_obstruction_height(text):
    height = single_height_m(text)
    vertical = re.search(r"높이|바닥\s*위|통로면.{0,5}위|바닥에서", text)
    return bool(vertical and height is not None and 0 < height <= 2)


def elevated_work_height(text):
    height = single_height_m(text)
    vertical = re.search(r"높이|바닥.{0,6}위|(?:미터|cm|m)\s*(?:작업대|위에서)", text)
    return bool(vertical and height is not None and height >= 2)


def insufficient_vessel_fence(text):
    if re.search(r"(?:울타리|방호\s*울).{0,6}(?:없|두지\s*않|미설치)", text):
        return not re.search(r"없지\s*않", text)
    if not re.search(r"울타리\s*높이[가는]?\s*\d", text):
        return False
    height = single_height_m(text)
    return height is not None and 0 <= height < 0.9


FACILITY_HAZARDS = {
    "UNAVAILABLE-WALKWAY": FacilityHazard(
        "art22:p1", "작업장 보행 통로 미설치 통로 철거 차단",
        (r"통로|통행로|보행로|출입구|입구", r"직원|근로자|사람|걸을|지날|다니",
         r"(?:통로|통행로|보행로)(?:가|를)?\s*(?:없|철거|가로막)|지날\s*길.{0,3}없|통행할\s*수\s*없"),
        r"가로막지|길.{0,5}없지\s*않|통로가\s*없지\s*않|철거하지|철거\s*(?:예정|계획)|통행에\s*지장.{0,4}없|별도.{0,8}(?:우회로|통로).{0,6}(?:확보|있)|비상구"),
    "MISSING-BUILDING-FIRE-EQUIPMENT": FacilityHazard(
        "art243:p1", "건축물 사업장 소화설비 미설치",
        (r"건물|건축물", r"소화설비|소화\s*기구",
         r"(?:소화설비|소화\s*기구).{0,20}(?:없|빠져|미설치|설치되어\s*있지\s*않|마련하지\s*않)"),
        r"빠져\s*있지\s*않|없지\s*않|미설치가\s*아니|(?:보완|설치)\s*완료|설치할\s*예정인\s*건물"),
    "INEFFECTIVE-EXHAUST-HOOD": FacilityHazard(
        "art72:p0", "국소배기 후드 유해물질 발산원 포집 불량",
        (r"후드", r"흄|분진|미스트|유해\s*증기|유해\s*가스",
         r"발생원|발산원|발생하는|생기는|외부식|리시버식",
         r"멀리|후드.{0,5}없|반대편|포집하지\s*못"),
        r"멀리\s*떨어지지|모든\s*발생원.{0,10}설치|포집.{0,8}(?:정상|양호)|없지\s*않|못하는\s*것은\s*아니"),
    "UNSECURED-MACHINE-RESTART": FacilityHazard(
        "art92:p2", "청소 정비 기계 정지 후 제삼자 재기동 잠금 표지 미비",
        (r"세척|청소|닦|교체|정비|수리|급유", r"정지시|멈춘|멈추고|전원.{0,5}(?:끈|차단)",
         r"잠금|잠그|표지", r"다른\s*(?:직원|사람|작업자)|옆\s*사람|동료|제삼자",
         r"(?:잠금|표지|잠그).{0,18}(?:없|하지\s*않|미설치)|다시\s*켰|전원.{0,6}다시\s*넣"),
        r"재기동.{0,6}(?:불가|방지됨)|잠금.{0,10}(?:완료|정상)|(?:정비|작업|세척|청소).{0,6}(?:완료한|마친)\s*(?:후|뒤)"),
    "UNPROTECTED-OPENING": FacilityHazard(
        "art43:p1", "바닥 개구부 추락 방호 덮개 안전난간",
        (r"개구부|(?:바닥|발판).{0,18}(?:구멍|점검구|뚫린)|(?:발판|통로).{0,3}끝", r"바닥|작업발판|통로|추락|아래층",
         r"(?:덮개|난간|울타리|방호망).{0,15}(?:없|미설치|빠져|떼어|제거|설치하지\s*않)|덮이지\s*않"),
        r"없지\s*않|없.{0,5}(?:것은|게)\s*아니|추락.{0,8}위험.{0,3}없|"
        r"(?:난간|덮개|울타리|방호망).{0,7}(?:튼튼|고정돼|설치되어|설치돼|설치했|설치된)"),
    "EXPOSED-LIVE-PANEL": FacilityHazard(
        "art301:p1", "배전반 분전반 충전부 노출 접촉 감전",
        (r"배전반|분전반|전기반|개폐기", r"충전부|충전\s*단자|활선",
         r"노출|드러나|드러난|가려져\s*있지\s*않|절연\s*덮개.{0,6}없",
         r"(?:손|팔).{0,12}(?:닿|댈|대는|접촉)|(?:사람|작업자|직원).{0,12}(?:접근|접촉)"),
        r"노출되지|노출(?:돼|되어)\s*있지\s*않|닿을\s*수\s*없|닿지|댈\s*수\s*없|접촉할\s*수\s*없|접근할\s*수\s*없|전원.{0,5}차단.{0,8}무전압"),
    "BLOCKED-EMERGENCY-EXIT": FacilityHazard(
        "art18:p0", "비상구 비상통로 적치 장애 대피 불가",
        (r"비상구|비상문|비상\s*통로|비상\s*출입문",
         r"가로막|막아서|막혀|막혔|대피할\s*길.{0,5}끊|앞.{0,10}막[아고은]|통행.{0,4}불가|문.{0,8}(?:열리지\s*않|열\s*수\s*없)|"
         r"(?:대피|통과|지날)\s*(?:가\s*불가능|할\s*수\s*없|수\s*없)"),
        r"막히지|막혀\s*있지\s*않|막지\s*않|막아\s*(?:두|놓)지\s*않|막힌\s*곳.{0,4}없|치워.{0,10}(?:열|통행)|다시\s*열[렸려]"),
    "UNGUARDED-FAN": FacilityHazard(
        "art127:p0", "배기팬 송풍기 선풍기 회전 날개 접촉 방호망",
        (r"배기\s*팬|환풍기|송풍기|선풍기", r"날개|회전익",
         r"(?:덮개|망|울타리|가드).{0,7}(?:없|빠져|벗겨|미설치|제거)|망.{0,3}깨져|날개.{0,5}노출",
         r"손(?:가락)?.{0,17}(?:닿|댈|접촉|들어)|(?:직원|작업자).{0,14}날개에\s*접촉|접촉.{0,4}(?:위험|우려)|손가락.{0,5}끼"),
        r"닿지|닿을\s*수\s*없|댈\s*수\s*없|접촉할\s*수\s*없|노출되지|망.{0,6}(?:설치돼|설치되어|복구)|"
        r"없지\s*않|없.{0,5}(?:것은|게)\s*아니"),
    "UNSTABLE-STORED-LOAD": FacilityHazard(
        "art3:p2", "적재물 자재 통로 전도 붕괴 지지",
        (r"적재|쌓|포개|더미|세워\s*둔", r"자재|식자재|화물|제품|박스|상자|물품|맥주통|쟁반|상판",
         r"기울|기운|한쪽으로\s*기댄|쏠려|쏠린|불안정|받침\s*없이", r"무너|붕괴|넘어질|넘어오|쓰러질|흔들"),
        r"기울지|무너지지|넘어지지|쏠리지|(?:붕괴|전도).{0,6}(?:없|해소)|"
        r"접근.{0,6}(?:차단|금지|불가)|출입.{0,5}(?:금지|통제)|안정적으로.{0,8}고정"),
    "HOT-WORK-COMBUSTIBLES": FacilityHazard(
        "art241:p2", "용접 절단 불티 비산 가연성 포장재 화재",
        (r"용접|열절단|가스(?:로)?\s*절단", r"불티|불꽃|스파크",
         r"종이|골판지|포장재|목재|가연물|가연성", r"떨어|튀|튄|튈|튑|날아|옮겨붙|닿|불티에\s*노출"),
        r"불티.{0,12}(?:튀지|닿지|떨어지지)|가연물.{0,8}(?:없|제거)|"
        r"용접.{0,6}(?:않|중단)|방화포로.{0,8}(?:막|차단)"),
    "PRESSURIZED-MAINTENANCE": FacilityHazard(
        "art92:p4", "배관 설비 정비 잔압 압축 유체 분출 감압",
        (r"배관|탱크|압력용기|호스|온수\s*설비", r"분해|분리|개방|해체|열어|열기|풀[어는]|푸는",
         r"분출|뿜|잔압|압축|가압",
         r"(?:감압|압력.{0,4}(?:빼|방출|해소)).{0,6}(?:전|않|않아)|미감압|잔압.{0,6}(?:남|있는)"),
        r"감압.{0,6}(?:완료|마친|한\s*(?:뒤|후))|잔압.{0,5}(?:없|제거)|분해하지|개방하지"),
    "MISPLACED-WORKPLACE-WASTE": FacilityHazard(
        "art4:p0", "작업장 청결 지정 장소 외 폐기물 투기",
        (r"폐기물|쓰레기|찌꺼기|폐비닐", r"버리|버린|버렸|버려|내버",
         r"지정.{0,12}(?:대신|아닌|아니|넣지)|정해진.{0,12}(?:비워|대신)|수거함.{0,27}넣지"),
        r"버리지\s*않|투기하지|지정.{0,10}(?:장소|통)에만\s*버"),
    "MISSING-ROUTE-MARKING": FacilityHazard(
        "art22:p2", "보행 통로 주요 분기 지점 통로표시 누락",
        (r"통로|보행\s*경로", r"분기|교차|합류|갈라지|주\s*보행", r"표시|표식",
         r"(?:표시|표식).{0,12}(?:없|지워|않|누락)"),
        r"없지\s*않|다시\s*표시|복구했|재도색했"),
    "LOW-PASSAGE-OBSTRUCTION": FacilityHazard(
        "art22:p3", "일반 보행 통로 바닥 위 머리 높이 장애물",
        (r"통로|복도|보행로", r"튀어나|늘어져|가로질|가로막|가로지르",
         r"모서리|배관|줄이|봉|선반|장애물"),
        r"계단|고용노동부장관.{0,8}인정|불가피|부득이|튀어나오지|가로막지|제거했",
        height_test=passage_obstruction_height),
    "STORED-ITEMS-ON-STAIRS": FacilityHazard(
        "art27:p2", "계단 디딤판 적치물 설치 보관",
        (r"계단|층계", r"박스|상자|화분|받침대|용품|물건|짐|장비",
         r"쌓아|쌓여|쌓였|고정해|설치해|놓고\s*보관|늘어놓|줄지어\s*놓"),
        r"(?:계단|층계)\s*(?:옆|아래|밑)|쌓지|치웠|철거했|올려놓지"),
    "UNFENCED-HOT-VESSEL": FacilityHazard(
        "art48:p0", "가열 용기 케틀 피트 화상 질식 추락 방호 울타리",
        (r"케틀|가열\s*용기|호퍼|피트",
         r"빠질|떨어질|떨어지|굴러", r"울타리|방호\s*울"),
        r"빠지지|떨어지지|울타리.{0,8}(?:보수했|복구했)|위험.{0,3}없",
        height_test=insufficient_vessel_fence, law_evidence=r"뜨거운|끓이|끓는|화상|질식"),
    "DARK-ELEVATED-WORK": FacilityHazard(
        "art49:p0", "높은 위치 고소 작업 조명 부족 시야 불량",
        (r"작업|보수|교체|점검|닦|손질", r"어두|조명.{0,6}없|(?:투광등|작업등).{0,6}(?:꺼|고장)",
         r"높이|작업대|바닥.{0,5}위"),
        r"어둡지|조명.{0,6}복구|다시\s*밝|지상에서만",
        height_test=elevated_work_height),
    "LOCAL-EXHAUST-RECIRCULATION": FacilityHazard(
        "art75:p0", "고정식 국소배기장치 배기구 분진 미스트 실내 재유입",
        (r"국소\s*배기", r"흄|분진|미스트|증기|가스|연기",
         r"다시.{0,12}(?:들어|돌아|내보)|재유입|배출관.{0,8}실내"),
        r"공기정화.{0,12}이동식|이동식.{0,12}공기정화|재유입되지|들어오지\s*않|실외로만",
        law_evidence=r"고정(?:식|\s*국소)|건물.{0,8}덕트|고정.{0,8}배출관"),
    "BYPASSED-MACHINE-GUARD": FacilityHazard(
        "art93:p1", "기계 방호장치 해체 무력화 영업 중 가동",
        (r"육절기|반죽기|절단기|기계|분쇄기", r"보호장치|방호장치|연동장치|안전커버",
         r"떼고|해체|무력화|분리하고|정지시", r"영업|생산|물량|계속|수리\s*목적\s*없이|빨리"),
        r"장치.{0,7}(?:수리|조정|교체)(?:를?\s*위해|하는\s*중|\s*목적으로)|무력화하지|해체하지|원상복구"),
    "GLOVE-ROTATING-PART": FacilityHazard(
        "art95:p0", "회전 기계 날 축 헐렁한 장갑 말림",
        (r"회전|드릴", r"축|날|드릴", r"장갑", r"헐렁|늘어|실밥|손끝.{0,6}남",
         r"감기|감겨|감긴|말려|끌려"),
        r"감기지|말려들지|말림.{0,5}없|밀착.{0,6}(?:바꿔|교체)"),
    "UNPROTECTED-AISLE-CABLE": FacilityHazard(
        "art315:p0", "통로 바닥 전선 피복 운반차 압착 보호 미비",
        (r"통로|복도|보행로", r"바닥", r"연장선|전원선|이동전선|케이블|전선",
         r"카트|운반차|중량물|바퀴|대차", r"눌|짓눌|깔리|깔린|손상",
         r"보호.{0,8}(?:없|않|미설치)|덮개.{0,10}없"),
        r"손상.{0,8}우려.{0,3}없|피복.{0,5}손상되지|보호대.{0,6}(?:설치했|설치돼)"),
}


# Only reorder existing candidate cards when both an object and a specific exposure
# are reported. The usual confidence, date and paragraph gates still apply.
def observed_work_cards(text, facility_ids):
    if UNCERTAIN.search(text):
        return set()
    cards = set(facility_ids)
    if (re.search(r"통로|복도|통행로", text) and re.search(r"조도|조명|전등|밝기|채광", text)
            and not re.search(r"목표|기준|이상|개선|교체한 뒤|측정 예시|갱도|지하실", text)
            and any(float(n) < 75 for n in re.findall(r"(\d+(?:\.\d+)?)\s*(?:럭스|lx)", text, re.I))):
        cards.add("FOOD-03-H2")
    if (re.search(r"바닥|발밑|발\s*아래", text) and re.search(r"기름|국물|물기|고인\s*물", text)
            and re.search(r"미끄러(?:지|진|졌|져)", text) and not re.search(r"미끄러지지|미끄러진\s*적.{0,4}없", text)):
        cards.add("FOOD-05-H1")
    if (re.search(r"회전축|동력전달\s*벨트|체인.{0,5}기어", text)
            and re.search(r"노출된|드러나|덮개.{0,6}(?:없|빠)", text)
            and re.search(r"손(?:가락)?(?:이|을)?\s*닿|옷소매|앞치마.{0,8}끌려", text)):
        cards.add("FOOD-08-H5")
    if stair_guard_missing(text):
        cards.add("FOOD-03-H1")
    return cards


def stair_guard_missing(text):
    height = single_height_m(text)
    return (height is not None and height >= 1 and "계단" in text
            and re.search(r"개방|트인|열린|바깥쪽", text)
            and re.search(r"난간.{0,8}(?:없|파손|빠졌|떼어|미설치)", text)
            and not re.search(r"없지\\s*않|떼어내지|다시\\s*설치|파손되지", text))
