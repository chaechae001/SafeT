"""Evidence required to suggest facility-specific cards and their law paragraphs."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class FacilityHazard:
    paragraph: str
    search_terms: str
    required: tuple[str, ...]
    excluded: str

    def matches(self, text):
        return (all(re.search(cue, text) for cue in self.required)
                and not re.search(self.excluded, text)
                and not UNCERTAIN.search(text))


UNCERTAIN = re.compile(r"알\s*수\s*없|여부.{0,8}(?:미확인|불명|모르)|(?:예시|예제)(?:이다|다|입니다)|인지\s*(?:모르|확인)|없다면|없을\s*경우|가정(?:한|하|해)")
FACILITY_HAZARDS = {
    "UNPROTECTED-OPENING": FacilityHazard(
        "art43:p1", "바닥 개구부 추락 방호 덮개 안전난간",
        (r"개구부|바닥.{0,8}(?:구멍|뚫린)", r"바닥|작업발판|통로|추락",
         r"(?:덮개|난간|울타리|방호망).{0,15}(?:없|미설치|빠져|떼어|제거)|덮이지\s*않"),
        r"없지\s*않|없.{0,5}(?:것은|게)\s*아니|추락.{0,8}위험.{0,3}없|"
        r"(?:난간|덮개|울타리|방호망).{0,7}(?:튼튼|고정돼|설치되어|설치돼|설치했|설치된)"),
    "EXPOSED-LIVE-PANEL": FacilityHazard(
        "art301:p1", "배전반 분전반 충전부 노출 접촉 감전",
        (r"배전반|분전반|전기반|개폐기", r"충전부|충전부분|활선",
         r"노출|드러나|드러난|절연\s*덮개.{0,6}없",
         r"손.{0,6}(?:닿|댈|대는|접촉)|(?:사람|작업자|직원).{0,12}(?:접근|접촉)"),
        r"노출되지|노출(?:돼|되어)\s*있지\s*않|닿을\s*수\s*없|닿지|댈\s*수\s*없|접촉할\s*수\s*없|접근할\s*수\s*없|전원.{0,5}차단.{0,8}무전압"),
    "BLOCKED-EMERGENCY-EXIT": FacilityHazard(
        "art18:p0", "비상구 비상통로 적치 장애 대피 불가",
        (r"비상구|비상\s*통로|비상\s*출입문",
         r"가로막|막혀|막혔|앞.{0,10}막[아고은]|통행.{0,4}불가|문.{0,8}(?:열리지\s*않|열\s*수\s*없)|"
         r"(?:대피|통과|지날)\s*(?:가\s*불가능|할\s*수\s*없|수\s*없)"),
        r"막히지|막혀\s*있지\s*않|막지\s*않|막아\s*(?:두|놓)지\s*않|막힌\s*곳.{0,4}없|치워.{0,10}(?:열|통행)|다시\s*열[렸려]"),
    "UNGUARDED-FAN": FacilityHazard(
        "art127:p0", "배기팬 송풍기 선풍기 회전 날개 접촉 방호망",
        (r"배기\s*팬|환풍기|송풍기|선풍기", r"날개|회전익",
         r"(?:덮개|망|울타리|가드).{0,7}(?:없|빠져|벗겨|미설치|제거)|날개.{0,5}노출",
         r"손(?:가락)?.{0,7}(?:닿|댈|접촉)|접촉.{0,4}(?:위험|우려)|손가락.{0,5}끼"),
        r"닿지|닿을\s*수\s*없|댈\s*수\s*없|접촉할\s*수\s*없|노출되지|망.{0,6}(?:설치돼|설치되어|복구)|"
        r"없지\s*않|없.{0,5}(?:것은|게)\s*아니"),
}
