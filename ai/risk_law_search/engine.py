"""카드·법령 색인을 만들고 키워드로 조회한다.

방식(mode)
- hybrid(기본): e5 임베딩 의미 점수 + 키워드(TF-IDF) 점수를 섞는다. 저장은 LangChain Chroma.
- keyword: 키워드 점수만 쓴다. 모델·추가 패키지가 없는 환경용.

점수(관련도 0~1)
- 의미 점수는 검색어마다 '중앙값 → 0, 최고값 → 1'로 맞춘다. 키워드 점수는 최고값으로 나눈다.
- 혼합 = W·의미 + (1−W)·키워드. 벌칙·과태료·양벌규정 조문은 의무 근거가 아니어서 ×0.7.
- 관련도는 검색 순위용이다. 위험도나 법령 적용 판단이 아니다.

규칙
- 카드(위험) 검색: check·case 카드만. reference 카드는 대책 출처로만 보존한다.
- 법령 검색: 파일명 앞 번호 순서(01 → … → 08)로 문서를 보고, 관련 조문이 있는 첫 문서에서 멈춘다.
  관련 조문 = 혼합 점수가 기준 이상이고 키워드도 일부 겹치는 조문(모델만으로 고른 조문은 인정하지 않음).
- 카드–법령 연결: 카드 고유 내용(기기·사고 유형·제목·본문)과 가장 가까운 관련 조문 상위 LINK_K개.
  단, 카드 위험유형과 주제가 맞는 조문만 쓴다(risk_topics.json). 맞는 조문이 없으면 연결하지 않는다.
  카드 laws의 법령은 'card_cited'로 따로.
- 플랫폼 입력 분석(analyze): 글·음성은 문장(낱말 나열은 낱말, 나열형 연결 어미는 절), 등록 기기는 기기마다 한 단위. 단위마다 위험요인 1~3개,
  위험요인마다 법령 1개(가장 가까운 조문 1순위 → 카드 기재 법령 → 없음).
"""
import datetime
import os
import json
import re
import statistics
import time
from pathlib import Path

from ai.law_direct_duties import applicable_candidates, object_fall_context, fryer_fire_evidence, non_incident_fryer_fire
from .cards import card_context_text, card_law_text, card_search_text, load_cards
from .laws import load_laws
from .textindex import TextIndex, make_tokenizer
from ai.law_direct_duties import equipment_observations
from ai.facility_hazards import FACILITY_HAZARDS, observed_work_cards
from ai.electrical_context import damaged_wiring, water_at_outlet

HERE = Path(__file__).resolve().parent
LINK_K = 3
MAX_RISKS = 3   # 분석 단위당 위험요인 최대 개수(최소 1개)
VEHICLE_CARD = "VEH-FIRE-01"
VEHICLE_EQUIPMENT = re.compile(r"(?:차량|자동차|승용차|승합차|화물차|트럭|버스)(?:용|\s*(?:안|내부|내|에|에는|에\s*비치한))?\s*소화기")
KITCHEN_ACTIVITY = re.compile(r"주방|조리|튀김|식용유|K\s*급", re.I)
OPTION_N = 3    # 현재 조치 사항·개선 조치 사항 각각 제시 개수(항상 이 개수로 채움)
SIMILAR_K = 15  # 조치 항목을 채울 때 볼 비슷한 카드 수
MAX_UNITS = 60  # 한 번에 분석하는 단위 수 상한
# 문장 경계: 마침표·물음표·느낌표(소수점 제외), 줄바꿈, 세미콜론
SENTENCE = re.compile(r"(?<=[.!?。？！])(?!\d)\s*|[\r\n;]+")
# 낱말 나열 구분: 띄어쓰기·쉼표·가운뎃점·빗금
KEYWORD_SEP = re.compile(r"[\s,，、·/]+")
# 문장을 나눌 나열형 연결 어미. '다가·어서·아서'(원인·순서로 한 사건)는 나누지 않는다.
CLAUSE_ENDINGS = {"고", "며", "으며", "는데", "은데", "ㄴ데", "지만", "거나"}
CONTEXT_W = 0.3  # 구역 공통 문구(구역명·대상 작업·예시 작업)의 키워드 비중
PENALTY_TITLES = ("벌칙", "과태료", "양벌규정")
PENALTY = 0.7
RULES = {
    "keyword": dict(card_min=0.10, law_min=0.12, law_ratio=0.6, link_min=0.12),
    # 혼합: 법령은 혼합 0.6 이상 + 키워드 원점수 0.2 이상, 카드는 혼합 0.45 이상(의미만으로도 인정).
    # 키워드 기준 0.2는 형태소 토큰화(kiwi) 기준이다. 예시 키워드에서 바른 조문 0.26~0.71, 엉뚱한 조문 0.14~0.18.
    "hybrid": dict(law_w=0.5, card_w=0.6, law_min=0.6, law_kw_min=0.2, card_min=0.45, link_min=0.6,
                   # 카드 기준 통과에는 절대 근거가 하나 더 필요하다: 키워드가 겹치거나(원점수 0.1 이상)
                   # 모델 원점수(코사인)가 0.83 이상. 의미 없는 입력은 원점수 0.81~0.82·키워드 0이었다.
                   card_kw_abs=0.1, card_sem_abs=0.83),
}
NEGATION = re.compile(r"(없[다어습고음]|않[다아습는고음]|안\s*(?:해|함|합니다|씁니다|써요|쓴다|씀)|아니[다요에]|미사용|하지\s*않)")
NOTICE = ("검색 결과는 확인용 후보입니다. 위험 확정·위험도 계산·법령 적용 확정이 아닙니다. "
          "법령은 보유 원문 기준이며 현행성·적용 조건은 담당자가 확인해야 합니다.")


RIDING = re.compile(r"오토바이|이륜차|이륜자동차|스쿠터|배달")
HELMET_MISSING = re.compile(r"(?:헬멧|안전모).{0,12}(?:안\s*(?:쓰|써|썼|착용)|미착용|미지급|없이|없어|착용하지|쓰지)|(?:미착용|미지급)\s*(?:헬멧|안전모)")
WET_RIDE = re.compile(r"빗길|눈길|우천|폭우|폭설|비(?:가)?\s*(?:오[는데]|올 때|내리)|눈(?:이)?\s*(?:오[는데]|내리)")
LIFT = re.compile(r"승강기|덤웨이터|엘리베이터")
OVERLOAD = re.compile(r"과적|과부하|(?:정격|적재|허용)?하중.{0,6}(?:초과|넘)|(?:짐|음식|그릇|화물|물건).{0,12}(?:너무\s*많이|과도하게|한도.{0,3}넘)")


CART = re.compile(r"대차|손수레|운반\s*카트|핸드카트|손카트|카트")
CART_MOVING = re.compile(r"밀(?:고|어|며|었|다)|밀어요|밀다가|밉니다|끌(?:고|어|며)|끕니다|카트로|대차로|수레로")
CART_UNUSED = re.compile(
    r"(?:대차|수레|카트)(?:는|를|가|도|로는|로)?\s*"
    r"(?:없이|없어|안\s*(?:쓰|써|밀|끌|옮)|(?:쓰|사용하|밀|끌|옮기)지(?:는)?\s*(?:않|못)|"
    r"(?:밀었|끌었|옮겼|썼)는지\s*(?:잘\s*)?모르)"
)


# A case title describes one concrete accident. Shared aisle/transport vocabulary
# in its narrative alone does not establish that the named object was involved.
CART_CASE_OBJECT = re.compile(r"도마|개수대|육절기|분쇄기|반죽기|튀김기|제면기|국솥")


# Only narrow to cart-specific cards when every word describes that single
# transport operation. An additional task, object or incident keeps normal recall.
CART_TRANSPORT_WORD = re.compile(
    r"(?:(?:운반)?대차|손수레|(?:운반|핸드|손)?카트|식자재|식재료|짐|상자|물건|운반물)(?:에|에서|를|을|로|에다|만|로만)?"
    r"|높이|높게|많이|쌓(?:아|아서|고)|싣고|실어|밀(?:고|어요|면서|다가)|끌(?:고|어요)|다녀요|다닙니다"
)


# A loose cookware handle warrants inspection even if the input does not yet
# establish that an object could fall during work. Match only an isolated defect.
LOOSE_COOKWARE_HANDLE = re.compile(
    r"(?:(?:조리용|양념|소스|주방용)\s*)?(?:프라이팬|후라이팬|팬|냄비|대야)(?:의|에)?\s*"
    r"손잡이(?:의|에|가|는)?\s*(?:고정\s*)?(?:(?:나사|볼트)(?:가|는)?\s*)?"
    r"(?:흔들(?:려|립니)|헐거(?:워|워졌|운)|느슨(?:해|한)|풀(?:려|렸))[가-힣]*[.!?]?"
)


# These accident cards share object and storage terms with falling-load reports.
# A second hazard needs its own cue in the original work description.
FALL_SECONDARY_CUES = {
    "OPS-03-H4": re.compile(r"무거|무겁|무게|중량|허리|근골격|삐끗|[0-9]+\s*(?:kg|킬로)", re.I),
    "OPS-10-C1": re.compile(r"도마"),
    "FOOD-04-C1": re.compile(r"착화|발화|화재|불이\s*(?:붙|났)"),
    "EDU-C3": re.compile(r"뜨거|뜨겁|고온|화상|데이|데였"),
}


def moving_cart(text):
    return bool(CART.search(text) and CART_MOVING.search(text) and not CART_UNUSED.search(text))


# Underfoot moisture and pedestrian movement must be present together.
WET_WALKING_SURFACE = re.compile(
    r"(?:젖은|축축한|물기\s*있는)\s*(?:매트|바닥|통로|경사로)|"
    r"(?:응축수|결로수|물웅덩이)(?:\s*자국)?\s*(?:위|주변)|"
    r"(?:비\s*오는|비가\s*내리는|빗물에\s*젖은)[^.!?]{0,20}(?:경사로|보행로|인도)"
)
PEDESTRIAN_MOVEMENT = re.compile(r"밟|걷|걸어|걸었|뛰|뛴|지나다|지나가|지나갔|보행")
DRY_WALKING_SURFACE = re.compile(
    r"말랐|마른|말린|건조한|물기.{0,4}없|미끄럽지\s*않|"
    r"밟지\s*않|걷지\s*않|지나가지\s*않|피해\s*(?:걷|걸|지나)"
)


def card_context_terms(text):
    """Use work context to translate everyday descriptions into card vocabulary."""
    terms = [hazard.search_terms for hazard in FACILITY_HAZARDS.values() if hazard.matches(text)]
    terms.extend(equipment_observations(text).values())
    if damaged_wiring(text):
        terms.append("손상된 절연피복 배선 전선 접촉 감전")
    if water_at_outlet(text):
        terms.append("세척기계 물청소 콘센트 전기 누전 감전")
    if (WET_WALKING_SURFACE.search(text) and PEDESTRIAN_MOVEMENT.search(text)
            and not DRY_WALKING_SURFACE.search(text)):
        terms.append("작업장 바닥 물기 미끄러짐 넘어짐")
    if object_fall_context(text) or LOOSE_COOKWARE_HANDLE.fullmatch(text.strip()):
        terms.append("보관 취급 상자 조리용기 물체 낙하 맞음")
    # Match the hazardous part or task, instead of just the equipment name.
    if re.search(r"혼합기|반죽기|교반기|믹서", text):
        if (re.search(r"벨트|풀리|동력\s*전달부|회전축", text)
                and re.search(r"노출(?:돼|되|된|되어)|덮개.{0,6}(?:없|미설치)|가드.{0,6}(?:없|미설치)", text)
                and not re.search(r"노출되지|노출(?:돼|되어)\s*있지\s*않|덮개.{0,6}(?:있음|설치됨)", text)):
            terms.append("동력전달부 속도조절부 가공부 안전가드 미설치")
        if re.search(r"청소|정비|세척", text) and re.search(r"기동|스위치|재가동", text):
            terms.append("혼합기 청소 작업 기계 운전 정지 전원 차단")
    if moving_cart(text):
        terms.append("운반대차 운반용 기구 이동대차")
        if re.search(r"높이|높게|과적|편하중|쏠리|무리하게 쌓", text):
            terms.append("과적재 편하중 운반물 떨어짐")
    if RIDING.search(text):
        if HELMET_MISSING.search(text):
            terms.append("승차용 안전모 개인 보호구 미착용")
        if WET_RIDE.search(text):
            terms.append("우천 기상조건 기상 악화 빗길 미끄러짐")
    if LIFT.search(text) and OVERLOAD.search(text):
        terms.append("적재하중 미준수 적재하중을 넘겨 운반구 고장")
    return terms


def _law_text(u):
    return " ".join(x for x in (u["law_name"], u["article_title"], u["heading"].split(" > ")[-1], u["search_text"]) if x)


def _relative(values):
    """의미 점수를 검색어별로 0~1로 맞춘다(중앙값 0, 최고값 1)."""
    if not values:
        return []
    mid, best = statistics.median(values), max(values)
    span = best - mid
    return [0.0 if span <= 1e-9 else min(1.0, max(0.0, (v - mid) / span)) for v in values]


def exclusion_reason(title, context, ex):
    if any(g in title for g in ex.get("generic_titles", ())):
        return "일반 조항"
    cause = next((w for w in ex.get("cause_terms", ()) if w in title and w not in context), None)
    return f"원인 불일치({cause})" if cause else None


class Engine:
    def __init__(self, data_dir, card_file=None, as_of=None, synonyms=None, mode="hybrid",
                 model=None, index_dir=None, log=print, tokenizer="kiwi", topics=None):
        t0 = time.time()
        if mode not in RULES:
            raise ValueError(f"mode는 {', '.join(RULES)} 중 하나입니다.")
        self.mode, self.rule = mode, RULES[mode]
        data_dir = Path(data_dir)
        mapping_path = os.getenv("SAFET_LAW_MAPPING_V2")
        bundle = json.loads(Path(mapping_path).read_text(encoding="utf8")) if mapping_path else None
        self.as_of = (as_of or os.getenv("RISK_LAW_AS_OF")
                      or (bundle["as_of"] if bundle is not None else datetime.date.today().isoformat()))
        self.docs, self.units = load_laws(data_dir)
        self.cards, self.card_meta = load_cards(card_file or data_dir / "risk_card_data.md")
        supplement, supplement_meta = load_cards(HERE / "vehicle_fire_card.jsonl")
        self.cards.extend(c for c in supplement if all(original["id"] != c["id"] for original in self.cards))
        self.card_meta["supplement"] = supplement_meta
        self.synonyms = {k: v for k, v in json.loads(
            Path(synonyms or HERE / "synonyms.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
        actions = json.loads((HERE / "measure_actions.json").read_text(encoding="utf-8"))
        self.actions_version = actions["version"]
        self.actions = {v["original"]: v["action"] for v in actions["items"].values()}
        topic_doc = json.loads(Path(topics or HERE / "risk_topics.json").read_text(encoding="utf-8"))
        self.topics = topic_doc["topics"]
        self.topic_exclude = topic_doc.get("exclude", {})  # C에서 쓰지 않는 일반·특정 원인 조문
        # 주제어는 조문 제목·장절 제목에서만 찾는다. 법령명까지 넣으면 법령 전체가 통과한다.
        self.unit_topic_text = [f"{u['article_title']} {u['heading']}" for u in self.units]
        self.unit_by_id = {u["id"]: u for u in self.units}
        self.unit_pos = {u["id"]: i for i, u in enumerate(self.units)}
        self.card_by_id = {c["id"]: c for c in self.cards}
        # 평가일 기준 시행 중인 조각만 검색한다(시행 예정 판은 보존만).
        self.law_pos = [i for i, u in enumerate(self.units)
                        if not (u["effective_from"] and u["effective_from"] > self.as_of)]
        self.law_allowed = set(self.law_pos)
        self.tokenizer = make_tokenizer(tokenizer)
        self.law_index = TextIndex([_law_text(u) for u in self.units], self.tokenizer)
        self.penalty = [PENALTY if self.units[i]["article_title"] in PENALTY_TITLES else 1.0 for i in self.law_pos]
        self.search_cards = [c for c in self.cards if c["kind"] in ("checklist", "case")]
        self.card_index = TextIndex([card_search_text(c) for c in self.search_cards], self.tokenizer)
        self.card_context_index = TextIndex([card_context_text(c) for c in self.search_cards], self.tokenizer)
        # Facility cards have explicit evidence requirements. Their vocabulary should
        # affect document frequencies only when the corresponding search is enabled.
        self.general_positions = [i for i, c in enumerate(self.search_cards) if c["id"] not in FACILITY_HAZARDS]
        general = [self.search_cards[i] for i in self.general_positions]
        self.general_terms = TextIndex([card_search_text(c) for c in general], self.tokenizer)
        self.general_context = TextIndex([card_context_text(c) for c in general], self.tokenizer)
        self.model_info = None
        self.alt_law = None  # B 경로(law_kure.KureLawFinder). 서버가 붙인다.
        # 위험요인 법령(law) 정책: "card"(A, 카드 연결) | "topic_kure"(C, B 후보 + 위험유형 주제 확인).
        # topic_kure는 alt_law가 있어야 한다. 서버 기본값은 topic_kure(2026-11-20 비교 결과로 선택).
        self.law_policy = "card"
        self.law_note = None  # 정책을 쓰지 못해 대체했을 때 이유(화면 경고)
        self.scenarios = None  # 위험도 시나리오 연결(scenario_map.ScenarioLinker). 등급 계산은 하지 않는다.
        self.controls = None  # 대책 → 기준 조치 연결(control_map.ControlMapper). 서비스 위험도 계산용 ID를 붙인다.
        if mode == "hybrid":
            self._load_semantic(model, index_dir or HERE / ".index", log)
        self.precomputed = None
        if bundle is not None:
            if (bundle["version"] != 2 or bundle["as_of"] != self.as_of
                    or bundle["source_hashes"] != [d["sha256"] for d in self.docs]
                    or bundle.get("supplement_hash") != self.card_meta.get("supplement",{}).get("sha256")
                    or bundle["card_hash"] != self.card_meta["sha256"]
                    or set(bundle["cards"]) != {c["id"] for c in self.search_cards}):
                raise ValueError("법령 매핑 버전·기준일·원본이 다릅니다. 배치를 다시 실행하세요.")
            self.precomputed = bundle["cards"]
        self.links = self._link_all()
        self.similar = self._similar_cards()
        self.build_seconds = round(time.time() - t0, 2)

    def _similar_cards(self):
        """검색 대상 카드마다 비슷한 카드 순서(자기 제외). 조치 항목을 3개로 채울 때 쓴다."""
        ids = [c["id"] for c in self.search_cards]
        if self.mode == "hybrid":
            rows = self.card_sem.scores(self.card_sem.matrix)
        else:
            rows = []
            for c in self.search_cards:
                s = self.card_index.scores(card_search_text(c))
                rows.append([s.get(i, 0.0) for i in range(len(ids))])
        out = {}
        for i, cid in enumerate(ids):
            order = sorted((j for j in range(len(ids)) if j != i and ids[j] not in FACILITY_HAZARDS and (cid == VEHICLE_CARD) == (ids[j] == VEHICLE_CARD)), key=lambda j: (-rows[i][j], j))
            out[cid] = [ids[j] for j in order[:SIMILAR_K]]
        return out

    # ---------- 의미 색인 ----------
    def _load_semantic(self, model, index_dir, log):
        from .semantic import DEFAULT_MODEL, E5Embeddings, SemanticIndex
        self.embedder = E5Embeddings(model or DEFAULT_MODEL)
        units = [self.units[i] for i in self.law_pos]
        self.law_sem = SemanticIndex(
            "laws", [u["id"] for u in units], [_law_text(u) for u in units],
            [dict(doc_no=u["doc_no"], doc_order=u["order"][0] * 100 + u["order"][1], locator=u["locator"],
                  law_name=u["law_name"], effective_from=u["effective_from"] or "") for u in units],
            self.embedder, index_dir, log)
        self.card_sem = SemanticIndex(
            "cards", [c["id"] for c in self.search_cards], [card_search_text(c) for c in self.search_cards],
            [dict(kind=c["kind"], risk_type=c["risk_type"], section=c["section"] or "") for c in self.search_cards],
            self.embedder, index_dir, log)
        self.model_info = dict(model=self.embedder.model_name, store="langchain_chroma", index_dir=str(index_dir),
                               law_collection=self.law_sem.name, card_collection=self.card_sem.name)

    # ---------- 점수 ----------
    def _law_scores(self, text, qvec=None):
        """시행 중 법령 조각별 (혼합 점수, 의미 0~1, 키워드 원점수). 키 = units 번호."""
        kw = self.law_index.scores(text, self.law_allowed)
        if self.mode == "keyword":
            return {i: (s, None, s) for i, s in kw.items()}
        sem = _relative(self.law_sem.scores([qvec])[0])
        kwv = [kw.get(i, 0.0) for i in self.law_pos]
        top = max(kwv, default=0.0) or 1.0
        w = self.rule["law_w"]
        return {i: ((w * s + (1 - w) * k / top) * p, s, k)
                for i, s, k, p in zip(self.law_pos, sem, kwv, self.penalty)}

    def _law_relevant(self, scores):
        """관련 조문 판정 기준과 통과 목록."""
        if self.mode == "keyword":
            best = max((v[0] for v in scores.values()), default=0.0)
            cut = max(self.rule["law_min"], self.rule["law_ratio"] * best)
            ok = {i: v for i, v in scores.items() if v[0] >= cut}
        else:
            best = max((v[0] for v in scores.values()), default=0.0)
            cut = self.rule["law_min"]
            ok = {i: v for i, v in scores.items() if v[0] >= cut and v[2] >= self.rule["law_kw_min"]}
        return ok, cut, best

    def _scoped_rank(self, original, expanded, qvec):
        observed_facilities = {cid for cid, hazard in FACILITY_HAZARDS.items() if hazard.matches(original)}
        rows = self._card_rank(expanded, qvec, include_facilities=bool(observed_facilities))
        vehicle = bool(VEHICLE_EQUIPMENT.search(original))
        kitchen = bool(KITCHEN_ACTIVITY.search(original))
        require_license_evidence = RIDING.search(original) and not re.search(r"면허|무자격", original)
        load_only = (LIFT.search(original) and OVERLOAD.search(original)
                     and not re.search(r"탑승|올라타|끼[임이였]|끼어|협착|출입문|손|몸|신체", original))
        cart_used = moving_cart(original)
        cart_only = cart_used and not re.search(r"들어|들고|들었|들다가|들어서|들어올|내려놓", original)
        cart_transport_only = cart_used and all(
            CART_TRANSPORT_WORD.fullmatch(word) for word in re.findall(r"[\w]+", original)
        )
        wire_damage = damaged_wiring(original)
        falling_object = object_fall_context(original)
        handle_only = bool(LOOSE_COOKWARE_HANDLE.fullmatch(original.strip()))
        scoped = []
        for row in rows:
            card = self.search_cards[row[0]]
            if card["id"] in FACILITY_HAZARDS and card["id"] not in observed_facilities:
                continue
            if card["id"] == "DAMAGED-WIRING" and not wire_damage:
                continue
            if handle_only and card["id"] != "KITCHEN-FALLING-OBJECT":
                continue
            if card["id"] == "KITCHEN-FALLING-OBJECT" and not (falling_object or handle_only):
                continue
            if card["id"] == VEHICLE_CARD and not vehicle:
                continue
            if card["id"] != VEHICLE_CARD and vehicle and not kitchen:
                continue
            if cart_used and not LIFT.search(original) and LIFT.search(card["title"] + " " + card["section"]):
                continue
            if cart_transport_only and not CART.search(card["title"] + " " + card["text"]):
                continue
            if cart_used and card["kind"] == "case" and not CART.search(card["title"]):
                objects = CART_CASE_OBJECT.findall(card["title"])
                if objects and not any(obj in original for obj in objects):
                    continue
            if cart_only and not CART.search(card["text"]) and re.search(r"중량물|들어 올|들어올|혼자 들", card["title"]):
                continue
            if require_license_evidence and "면허" in card["title"]:
                continue
            if load_only and LIFT.search(card["section"]) and re.search(r"탑승|끼임|끼일|협착", card["title"]):
                continue
            scoped.append(row)
        if self.precomputed is not None:
            preferred = observed_work_cards(original, observed_facilities)
            preferred.update(equipment_observations(original))
            if falling_object:
                preferred.add("KITCHEN-FALLING-OBJECT")
            if wire_damage:
                preferred.add("DAMAGED-WIRING")
            if preferred:
                scoped.sort(key=lambda row: not (
                    self.search_cards[row[0]]["id"] in preferred and self._card_ok(row)))
        return scoped

    def _card_hits(self, original, text, qvec, k):
        return [r for r in self._scoped_rank(original, text, qvec) if self._card_ok(r)][:k]

    def _card_ok(self, row):
        """카드 기준 통과: 관련도 기준 이상 + (혼합 방식은) 키워드 겹침 또는 모델 원점수 절대 기준."""
        _, score, _, kw, sem_raw = row
        if score < self.rule["card_min"]:
            return False
        return self.mode == "keyword" or kw >= self.rule["card_kw_abs"] or sem_raw >= self.rule["card_sem_abs"]

    def _card_rank(self, text, qvec, *, include_facilities=True):
        """모든 검색 대상 카드의 (번호, 관련도, 의미 0~1, 키워드 원점수, 의미 원점수)를 관련도 순으로."""
        if include_facilities:
            positions = range(len(self.search_cards))
            own, ctx = self.card_index.scores(text), self.card_context_index.scores(text)
        else:
            positions = self.general_positions
            own, ctx = self.general_terms.scores(text), self.general_context.scores(text)
        if self.mode == "keyword":
            kw = {i: own.get(i, 0.0) + CONTEXT_W * ctx.get(i, 0.0) for i in set(own) | set(ctx)}
            return sorted(((positions[i], s, None, s, None) for i, s in kw.items() if s > 0), key=lambda x: (-x[1], x[0]))
        all_sem = self.card_sem.scores([qvec])[0]
        sem_raw = [all_sem[i] for i in positions]
        sem = _relative(sem_raw)
        n = len(positions)
        # 고유 문구와 구역 공통 문구를 따로 0~1로 맞춘 뒤 합친다. 함께 나누면 고유 문구가 하나도 안 겹칠 때
        # 공통 문구 점수가 최고값 1로 커져 카드 고유 위험보다 앞서게 된다.
        own_top = max(own.values(), default=0.0) or 1.0
        ctx_top = max(ctx.values(), default=0.0) or 1.0
        kwn = [(own.get(i, 0.0) / own_top + CONTEXT_W * ctx.get(i, 0.0) / ctx_top) / (1 + CONTEXT_W) for i in range(n)]
        raw = [own.get(i, 0.0) + CONTEXT_W * ctx.get(i, 0.0) for i in range(n)]
        w = self.rule["card_w"]
        rows = [(positions[i], w * s + (1 - w) * kwn[i], s, raw[i], sem_raw[i]) for i, s in enumerate(sem)]
        return sorted(rows, key=lambda x: (-x[1], x[0]))

    # ---------- 카드–법령 연결 ----------
    def _cited(self, card):
        out = []
        for text in card["laws"]:
            # 법령명이 같아도 뒤에 시행령·시행규칙이 붙으면 다른 법령이다(보유하지 않음).
            doc = next((d for d in self.docs if text.startswith(d["law_name"])
                        and not text[len(d["law_name"]):].lstrip().startswith(("시행령", "시행규칙"))), None)
            if not doc:
                out.append(dict(text=text, status="보유 법령 원문에 없음", unit_ids=[]))
                continue
            m = re.search(r"제(\d+)조(?:의(\d+))?", text[len(doc["law_name"]):])
            ids = []
            if m:
                key = f"art{m[1]}" + (f"-{m[2]}" if m[2] else "")
                ids = [u["id"] for i, u in enumerate(self.units)
                       if u["doc_id"] == doc["doc_id"] and f":{key}:" in u["id"] and i in self.law_allowed]
            out.append(dict(text=text, doc_id=doc["doc_id"], unit_ids=ids,
                            status="조문 연결" if ids else ("조문 번호 없음" if not m else "조문을 찾지 못함")))
        return out

    def card_topics(self, card):
        """카드 위험유형('·'로 나눔) 중 주제 사전에 있는 것과 없는 것."""
        parts = [p.strip() for p in (card["risk_type"] or "").split("·") if p.strip()]
        return [p for p in parts if p in self.topics], [p for p in parts if p not in self.topics]

    def topic_ok(self, card, i):
        """조문 조각 i가 카드 위험유형 중 하나의 주제와 맞는가(조문 제목·장절 제목의 주제어 또는 법령명)."""
        known, _ = self.card_topics(card)
        text, law = self.unit_topic_text[i], self.units[i]["law_name"]
        return any(any(t in text for t in self.topics[k]["terms"]) or law in self.topics[k].get("laws", ())
                   for k in known)

    def law_excluded(self, title, context):
        """C에서 쓰지 않는 조문인가: 일반·제재 조항, 또는 입력·카드에 없는 특정 원인 조문(risk_topics.json exclude)."""
        return exclusion_reason(title, context, self.topic_exclude)

    def _alt_topic(self, alt, card, text=""):
        """C: B 후보 중 카드 위험유형과 주제가 맞고, 일반 조항·원인 불일치 조문이 아닌 것만 순서대로 남긴다(없으면 확인 필요)."""
        context = f"{text} {card_search_text(card)}"
        ok, excluded = [], []
        for x in alt["candidates"]:
            if not self.topic_ok(card, self.unit_pos[x["id"]]):
                continue
            why = ("차량 작업 미확인" if self.vehicle_scope_mismatch(x["article_title"] or "", text) or ("자동차에 설치 또는 비치하는 소화기" in (x["article_title"] or "") and card["id"] != VEHICLE_CARD)
                   else self.law_excluded(x["article_title"] or "", context))
            if why:
                excluded.append(dict(id=x["id"], article_title=x["article_title"], reason=why))
            else:
                ok.append(x)
        known, _ = self.card_topics(card)
        return dict(method=f"{alt['method']}+topic", label="B+주제 확인(B 후보 중 위험유형과 주제가 맞는 것)",
                    candidates=ok, dropped=len(alt["candidates"]) - len(ok), excluded=excluded,
                    note=("주제가 맞는 후보가 없습니다 · 담당자 확인 필요" if not ok else
                          "검색 후보입니다. 적용 여부는 담당자가 확인합니다.")
                    + ("" if known else " · 위험유형이 주제 사전에 없음"))

    def _link_all(self):
        # 카드 고유 내용으로 연결한다. 대책 문장을 넣으면 '용기·장갑' 같은 낱말이 엉뚱한 조문과 겹쳤다(README 참고).
        texts = [self.expand(card_search_text(c))[0] for c in self.cards]
        qvecs = self.embedder.embed_queries(texts) if self.mode == "hybrid" else [None] * len(texts)
        links = {}
        for c, text, qv in zip(self.cards, texts, qvecs):
            scores = self._law_scores(text, qv)
            if self.mode == "keyword":
                ok = {i: v for i, v in scores.items() if v[0] >= self.rule["link_min"]}
            else:
                ok = {i: v for i, v in scores.items() if v[0] >= self.rule["link_min"] and v[2] >= self.rule["law_kw_min"]}
            on_topic = {i: v for i, v in ok.items() if self.topic_ok(c, i)}
            top = sorted(on_topic.items(), key=lambda x: (-x[1][0], x[0]))[:LINK_K]
            known, unknown = self.card_topics(c)
            links[c["id"]] = dict(nearest=[dict(unit_id=self.units[i]["id"], score=round(v[0], 3),
                                                semantic=None if v[1] is None else round(v[1], 3), keyword=round(v[2], 3))
                                           for i, v in top],
                                  topic=dict(risk_types=known, unknown_types=unknown,
                                             passed_score=len(ok), off_topic=len(ok) - len(on_topic)),
                                  card_cited=self._cited(c))
        return links

    # ---------- 조회 ----------
    def expand(self, query):
        added = card_context_terms(query)
        for key, values in self.synonyms.items():
            if key.lower() in query.lower():
                added += [v for v in values if v not in added and v.lower() not in query.lower()]
        return (query + " " + " ".join(added)).strip(), added

    def law_view(self, unit_id, score=None, detail=None):
        u = self.unit_by_id[unit_id]
        return dict(id=u["id"], doc_id=u["doc_id"], doc_no=u["doc_no"], law_name=u["law_name"], locator=u["locator"],
                    article_title=u["article_title"], heading=u["heading"], quote=u["quote"],
                    effective_from=u["effective_from"], future_version=u["future_version"],
                    future_note=u["future_note"], table_review_required=u["table_review_required"],
                    score=None if score is None else round(score, 3), score_detail=detail,
                    status="원문 대조 전 후보 · 적용 조건 미확인")

    def card_view(self, c, score=None, detail=None):
        link = self.links[c["id"]]
        current, improve = self.options(c)
        return dict(
            id=c["id"], kind=c["kind"], section=c["section"], target=c["target"], risk_type=c["risk_type"],
            title=c["title"], text=c["text"], machine_names=c["machine_names"], example_jobs=c["example_jobs"],
            current_options=current, improvement_options=improve,
            measures=c["measures"], measures_extra=c["measures_extra"],
            laws_recorded=c["laws_recorded"], source=c["source"], deaths_3y=c["deaths_3y"],
            score=None if score is None else round(score, 3), score_detail=detail,
            nearest_laws=[self.law_view(x["unit_id"], x["score"], dict(semantic=x["semantic"], keyword=x["keyword"]))
                          for x in link["nearest"] if not self.vehicle_scope_mismatch(
                              self.unit_by_id[x["unit_id"]]["article_title"], card_search_text(c))],
            card_cited_laws=[dict(x, units=[self.law_view(i) for i in x["unit_ids"]]) for x in link["card_cited"]])

    def _measure_relevance(self, text, query_tokens, title_tokens=frozenset()):
        """조치 문장과 입력의 낱말 겹침(드문 낱말일수록 큼). 입력 문장 낱말은 2배, 카드 제목 낱말은 1배.
        같은 단계 안에서 3개를 고를 때만 쓴다."""
        idf = self.card_index.idf
        toks = set(self.tokenizer(text))
        return (2 * sum(idf.get(t, 1.0) for t in toks & query_tokens)
                + sum(idf.get(t, 1.0) for t in toks & title_tokens))

    def options(self, c, query=""):
        """화면에서 고를 항목. 현재 조치 사항·개선 조치 사항을 각각 OPTION_N개로 채운다.

        문구: measure_actions.json의 간결한 방법 문구(text)를 보여 주고 원문은 original에 남긴다.
        정리표에 없는 원문은 원문 그대로 쓰고 action_reviewed=False로 표시한다.

        현재 조치 사항: ① 이 카드 직접 대책 → ② 비슷한 카드들의 직접 대책
        개선 조치 사항: ① 이 카드 보강 대책 → ② 비슷한 카드들의 보강 대책 → ③ 비슷한 카드들의 직접 대책
        같은 단계에서 넘치면 입력과 낱말이 많이 겹치는 순서로 고른다. 두 목록에 같은 문장은 넣지 않는다.
        문장을 새로 만들지 않고 카드 자료의 대책만 쓰며, 항목마다 출처를 남긴다.
        처음에는 아무것도 선택하지 않는다. 고르지 않은 항목을 '미실시'로 해석하지 않는다.
        """
        q = set(self.tokenizer(query)) if query else set()
        title = set(self.tokenizer(c["title"]))
        sims = [self.card_by_id[x] for x in self.similar.get(c["id"], [])]

        def item(mid, original, origin, origin_card, **extra_fields):
            key = re.sub(r"\s+", " ", original).strip()
            action = self.actions.get(key)
            return dict(id=mid, text=action or key, original=key, action_reviewed=bool(action),
                        origin=origin, origin_card=origin_card, **extra_fields)

        def direct(card, origin):
            return [item(f"{card['id']}:M{n}", t, origin, card["id"]) for n, t in enumerate(card["measures"], 1)]

        def extra(card, origin):
            return [item(f"{card['id']}:X{n}", m["text"], origin, m["from_card"] or card["id"], via_card=card["id"])
                    for n, m in enumerate(card["measures_extra"], 1)]

        def pick(tiers, used):
            out = []
            for tier in tiers:
                fresh = []
                for o in tier:
                    key = re.sub(r"\s+", "", o["text"])  # 정리 문구 기준으로 중복 제거
                    if key not in used:
                        used.add(key)
                        fresh.append(o)
                fresh.sort(key=lambda o: -self._measure_relevance(o["original"], q, title))  # 같은 점수는 원래 순서 유지
                out += fresh[:OPTION_N - len(out)]
                if len(out) >= OPTION_N:
                    break
            return out

        used = set()
        current = pick([direct(c, "이 카드 직접 대책")] + [direct(s, "유사 카드 직접 대책") for s in sims], used)
        improve = pick([extra(c, "이 카드 보강 대책")] + [extra(s, "유사 카드 보강 대책") for s in sims]
                       + [direct(s, "유사 카드 직접 대책") for s in sims], used)
        for o in current + improve:
            o["selected"] = False
        return current, improve

    @staticmethod
    def _detail(sem, kw):
        return dict(semantic=None if sem is None else round(sem, 3), keyword=round(kw, 3))

    def search(self, query, card_k=8, law_docs=1, law_k=5, law_start=None):
        query = (query or "").strip()
        if not query:
            raise ValueError("검색어를 입력해 주세요.")
        if len(query) > 500:
            raise ValueError("검색어는 500자 이하로 입력해 주세요.")
        expanded, added = self.expand(query)
        neg = NEGATION.search(query)
        qvec = self.embedder.embed_query(expanded) if self.mode == "hybrid" else None
        cards = [self.card_view(self.search_cards[i], s, self._detail(sem, kw))
                 for i, s, sem, kw, _ in self._card_hits(query, expanded, qvec, card_k)]

        relevant, cut, best = self._law_relevant(self._law_scores(expanded, qvec))
        if VEHICLE_EQUIPMENT.search(query) and not KITCHEN_ACTIVITY.search(query):
            relevant = {i: v for i, v in relevant.items()
                        if "자동차에 설치 또는 비치하는 소화기" in self.units[i]["article_title"]}
        trail, laws, found = [], [], 0
        start = not law_start
        for d in self.docs:
            row = dict(doc_id=d["doc_id"], doc_no=d["doc_no"], law_name=d["law_name"])
            if not start:
                start = d["doc_no"] == law_start
                trail.append(dict(row, status="이전 검색"))
                continue
            if found >= law_docs:
                trail.append(dict(row, status="미검색"))
                continue
            hits = sorted(((i, v) for i, v in relevant.items() if self.units[i]["doc_id"] == d["doc_id"] and not self.vehicle_scope_mismatch(self.units[i]["article_title"], query)),
                          key=lambda x: (-x[1][0], x[0]))
            if hits:
                found += 1
                laws += [self.law_view(self.units[i]["id"], v[0], self._detail(v[1], v[2])) for i, v in hits[:law_k]]
            trail.append(dict(row, status=f"관련 조문 {len(hits)}개" if hits else "관련 조문 없음"))
        hit_docs = [t["doc_no"] for t in trail if re.match(r"관련 조문 \d", t["status"])]
        more = bool(hit_docs) and any(t["status"] == "미검색" for t in trail)
        return dict(query=query, expanded_terms=added, as_of=self.as_of, mode=self.mode, notice=NOTICE,
                    negation=dict(found=bool(neg), phrase=neg.group(0) if neg else None,
                                  message="부정 표현이 있습니다. '없다·하지 않는다' 내용도 같은 단어로 검색되므로 결과를 직접 확인해 주세요." if neg else None),
                    cards=cards, cards_status="ok" if cards else "no_evidence",
                    laws=laws, laws_status="ok" if laws else "no_evidence",
                    law_rule=dict(order="파일명 앞 번호 순", mode=self.mode, cut=round(cut, 3), best=round(best, 3), docs=law_docs),
                    law_trail=trail, law_next_start=hit_docs[-1] if more else None)

    # ---------- 플랫폼 입력 분석(새 평가표 만들기 형식) ----------
    def keyword_list(self, part):
        """'칼 튀김기 선반 바닥'·'칼, 바닥'처럼 낱말만 나열한 문장이면 낱말 목록, 아니면 None.
        형태소 분석이 있으면 모든 낱말이 맨 명사일 때, 없으면 쉼표로 나열했을 때만 나눈다."""
        if hasattr(self.tokenizer, "bare_noun"):
            words = [w for w in KEYWORD_SEP.split(part) if w]
            ok = len(words) >= 2 and all(self.tokenizer.bare_noun(w) for w in words)
        else:
            words = [w.strip() for w in re.split(r"[,，、]+", part) if w.strip()]
            ok = len(words) >= 2 and all(len(w.split()) == 1 for w in words)
        return words if ok and len(words) <= MAX_UNITS else None

    def clauses(self, part):
        """'~하고 ~하는데 ~해요'처럼 나열형 연결 어미로 이어진 문장이면 절 목록, 아니면 None(형태소 분석 필요)."""
        if not hasattr(self.tokenizer, "clause_cuts"):
            return None
        cuts = self.tokenizer.clause_cuts(part.lower(), CLAUSE_ENDINGS)
        pieces, start = [], 0
        for c in cuts + [len(part)]:
            piece = part[start:c].strip(" ,，")
            if piece:
                pieces.append(piece)
            start = c
        # 낱말 하나뿐인 조각(예: '그리고')은 앞 조각에 붙인다.
        merged = []
        for p in pieces:
            if merged and len(p.split()) < 2:
                merged[-1] += " " + p
            else:
                merged.append(p)
        return merged if len(merged) >= 2 else None

    def split_units(self, text="", voice_text="", machines=()):
        """글·음성 전사문은 문장 단위, 등록 기기는 기기마다 한 단위로 나눈다. 같은 문장은 한 번만.
        낱말만 나열한 문장은 낱말마다(keyword=True), 나열형 연결 어미로 이어진 문장은 절마다(clause=True) 나눈다."""
        from ai.law_direct_duties import lacks_field_observation

        units, seen = [], set()
        for source, label, content in (("TEXT", "작업 설명", text), ("VOICE", "음성 전사문", voice_text)):
            parts = [p.strip(" \t·-•") for p in SENTENCE.split(content or "")]
            if self.precomputed is not None:
                # An introductory reminder must not supply evidence to the field observation that follows.
                scoped = []
                for part in parts:
                    clauses = re.split(r"(?:(?<=지만)|(?<=했고)|(?<=는데)|(?<=보니)|(?<=더니))[,，]?\s+", part, maxsplit=1)
                    scoped.extend(clauses if len(clauses) == 2 and lacks_field_observation(clauses[0]) else [part])
                parts = scoped
            n = 0
            for p in [p for p in parts if len(p) >= 2]:
                if self.precomputed is not None and lacks_field_observation(p):
                    # Keep attribution and uncertainty attached even with morphological clause splitting.
                    pieces = [(p, None)]
                else:
                    words = None if VEHICLE_EQUIPMENT.search(p) or card_context_terms(p) else self.keyword_list(p)
                    pieces = [(w, "keyword") for w in words] if words else \
                        [(c, "clause") for c in (self.clauses(p) or [])] or [(p, None)]
                for piece, kind in pieces:
                    key = re.sub(r"\s+", " ", piece)
                    if key in seen:
                        continue
                    seen.add(key)
                    n += 1
                    unit = dict(unit_id=f"{source}:{n}", source=source, source_label=label, text=piece)
                    if kind:
                        unit.update({kind: True, "from_text": p})
                    units.append(unit)
        for n, m in enumerate(machines or (), 1):
            name = (m.get("machine_nm") if isinstance(m, dict) else str(m) if m is not None else "") or ""
            name = name.strip()
            if len(name) < 1 or ("M:" + name) in seen:
                continue
            seen.add("M:" + name)
            code = m.get("machine_code") if isinstance(m, dict) else None
            units.append(dict(unit_id=f"MACHINE:{code or n}", source="MACHINE", source_label="등록 기기", text=name,
                              note="보유 기기이며 실제 사용·노출이 확인된 것은 아닙니다."))
        return units

    @staticmethod
    def vehicle_scope_mismatch(article_title, unit_text):
        if "자동차에 설치 또는 비치하는 소화기" not in article_title:
            return False
        # Use this input unit only: a delivery task elsewhere in the assessment is insufficient.
        return not re.search(r"자동차|차량|승용차|승합차|화물차|버스|트럭", unit_text)

    def _one_law(self, card_id, unit_text=''):
        """위험요인 하나에 붙일 법령 하나: 가장 가까운 조문 1순위 → 없으면 카드에 적힌 법령 → 없으면 없음."""
        link = self.links[card_id]
        if card_id == "KITCHEN-FALLING-OBJECT":
            unit_id = "law:02@20260302:art14:p2"
            if object_fall_context(unit_text) and self.unit_pos.get(unit_id) in self.law_allowed:
                return self.law_view(unit_id), "물체 낙하 단서 · 적용 조건 확인 필요"
            return None, "작업 중 물체 낙하 가능성 확인 필요"
        if card_id == VEHICLE_CARD:
            for citation in link["card_cited"]:
                for uid in citation["unit_ids"]:
                    if self.unit_by_id[uid]["locator"] == "제11조제1항":
                        return self.law_view(uid), "차량 점검 카드에 명시된 조문 · 차종 등 적용 조건 확인 필요"
            return None, "평가일에 대응하는 원문 확인 필요"
        for x in link["nearest"][:1]:
            if "자동차에 설치 또는 비치하는 소화기" in self.unit_by_id[x["unit_id"]]["article_title"] and not VEHICLE_EQUIPMENT.search(card_search_text(self.card_by_id[card_id])):
                return None, "차량 전용 조문 · 해당 작업의 법령을 직접 확인해 주세요"
            return self.law_view(x["unit_id"], x["score"], dict(semantic=x["semantic"], keyword=x["keyword"])), \
                "카드와 가장 가까운 조문(자동 연결 · 적용 미확인)"
        for cited in link["card_cited"]:
            if cited["unit_ids"]:
                return self.law_view(cited["unit_ids"][0]), "카드에 적힌 법령(원문 대조 전)"
        topic = link["topic"]
        if not topic["risk_types"]:
            reason = "위험유형이 주제 사전에 없어 자동 연결하지 않음"
        elif topic["off_topic"]:
            reason = "점수 기준을 넘은 조문은 있으나 위험유형과 주제가 맞지 않음"
        else:
            reason = "기준 이상 조문 없음"
        return None, reason + (" · 카드 기재 법령은 보유 원문에 없음" if link["card_cited"] else "") + " · 담당자 확인 필요"

    def analyze(self, text="", voice_text="", machines=(), photos=0):
        if not ((text or "").strip() or (voice_text or "").strip() or machines):
            raise ValueError("작업 설명, 음성 전사문, 등록 기기 중 하나 이상이 필요합니다.")
        if len(text or "") > 10000 or len(voice_text or "") > 10000:
            raise ValueError("작업 설명과 음성 전사문은 각각 10,000자 이하로 입력해 주세요.")
        units = self.split_units(text, voice_text, machines)
        if len(units) > MAX_UNITS:
            raise ValueError(f"분석 단위가 {MAX_UNITS}개를 넘습니다. 입력을 나눠 주세요.")
        fryer_report = fryer_fire_evidence(units) if self.precomputed is not None else ""
        queries = [self.expand(u["text"]) for u in units]
        qvecs = self.embedder.embed_queries([q for q, _ in queries]) if self.mode == "hybrid" else [None] * len(units)
        out, seen_cards = [], set()
        for u, (q, added), qv in zip(units, queries, qvecs):
            rows = self._scoped_rank(u["text"], q, qv)
            passed = [r for r in rows if self._card_ok(r)]
            if u.get("from_text"):
                # 낱말·절 단위는 앞 단위에서 고른 카드를 피한다. 모두 이미 나왔으면 1순위 하나만 둔다.
                fresh = [r for r in passed if self.search_cards[r[0]]["id"] not in seen_cards]
                passed = fresh or passed[:1]
            chosen = passed[:MAX_RISKS]
            low = not chosen and bool(rows)
            if low:
                chosen = rows[:1]  # 위험요인은 최소 1개. 기준 미달이면 확인 필요로 표시한다.
            if any(self.search_cards[row[0]]["id"] == "KITCHEN-FALLING-OBJECT" for row in chosen):
                # Dropping an unsupported secondary case should not promote a weaker fourth hit.
                chosen = [row for row in chosen
                          if (cue := FALL_SECONDARY_CUES.get(self.search_cards[row[0]]["id"])) is None
                          or cue.search(u["text"])]
            risks = []
            for i, s, sem, kw, _ in chosen:
                c = self.search_cards[i]
                seen_cards.add(c["id"])
                law, basis = self._one_law(c["id"], u["text"])
                current, improve = self.options(c, u["text"])
                risks.append(dict(
                    card_id=c["id"], kind=c["kind"], title=c["title"], text=c["text"], risk_type=c["risk_type"],
                    section=c["section"], current_options=current, improvement_options=improve,
                    measures=c["measures"], measures_extra=c["measures_extra"],
                    laws_recorded=c["laws_recorded"], source=c["source"],
                    score=round(s, 3), score_detail=self._detail(sem, kw),
                    low_confidence=low, status="기준 미달 · 확인 필요" if low else "위험 후보 · 현장 적용 확인 필요",
                    law=law, law_basis=basis))
                if self.alt_law and self.precomputed is None:
                    alt = self.alt_law.find(u["text"], c)
                    topic = self._alt_topic(alt, c, u["text"])
                    risks[-1].update(law_alt=alt, law_alt_topic=topic)
                    if self.law_policy == "topic_kure" and c["id"] != VEHICLE_CARD:
                        # C를 위험요인 법령으로 쓴다. A(카드 연결)는 law_card로 남겨 비교한다.
                        risks[-1].update(law_card=law, law_card_basis=basis,
                                         law=topic["candidates"][0] if topic["candidates"] else None,
                                         law_basis=("KURE 검색 후보 중 위험유형과 주제가 맞는 1순위(자동 연결 · 적용 미확인)"
                                                    if topic["candidates"] else topic["note"]))
                if self.precomputed is not None:
                    candidates = []
                    sentence = u.get("from_text") or u["text"]
                    law_input = sentence if non_incident_fryer_fire(sentence) else u["text"]
                    mapped = self.precomputed[c["id"]]["candidates"]
                    if (fryer_report and u["source"] == "MACHINE" and "튀김기" in u["text"]
                            and not low and any(entry.get("rule") == "fryer_oil_fire" for entry in mapped)):
                        law_input = fryer_report
                    if law_input != u["text"]:
                        risks[-1]["law_input_text"] = law_input
                    entries = applicable_candidates(mapped, law_input)
                    for entry in ([] if low else entries[:3]):
                        law = self.law_view(entry["id"], entry["score"])
                        if not self.vehicle_scope_mismatch(law["article_title"], u["text"]):
                            candidates.append(dict(law, summary=entry["summary"]))
                    risks[-1].update(law=candidates[0] if candidates else None, law_candidates=candidates, law_mapping_version=2,
                                     law_basis="검증된 검색 후보 · 작성자 확인" if candidates else "NO_LAW · 직접 근거 미확인")
                if self.scenarios:
                    risks[-1]["scenario"] = self.scenarios.for_card(c["id"])
                    sid = risks[-1]["scenario"].get("scenario_id")
                    # 시험 화면용 초안 등급. 계산만 하고 기록하지 않는다(기록은 명시적인 API에서만).
                    from .grading import grade_selection
                    risks[-1]["grades"] = grade_selection(self.scenarios, dict(card_id=c["id"], scenario_id=sid), draft=True)
                    if self.controls and sid:
                        for o in current + improve:
                            o["control"] = self.controls.link(sid, o["original"])
            neg = NEGATION.search(u["text"])
            out.append(dict(u, expanded_terms=added, risks=risks,
                            status="ok" if risks and not low else ("low_confidence" if low else "no_evidence"),
                            negation=dict(found=bool(neg), phrase=neg.group(0) if neg else None)))
        warnings = [self.law_note] if self.law_note else []
        if photos:
            warnings.append(f"사진 {photos}장은 분석하지 않았습니다. 이 조회 모듈에는 사진 기기 탐지가 연결되어 있지 않습니다.")
        if any(x["negation"]["found"] for x in out):
            warnings.append("부정 표현(없다·하지 않는다 등)이 있는 문장이 있습니다. 해당 문장의 결과는 직접 확인해 주세요.")
        return dict(as_of=self.as_of, mode=self.mode, notice=NOTICE, warnings=warnings,
                    rule=dict(risks_per_unit=f"1~{MAX_RISKS}", law_per_risk=1, card_min=self.rule["card_min"],
                              law_policy=self.law_policy, law_mapping_version=2 if self.precomputed is not None else 1),
                    summary=dict(units=len(out), risks=sum(len(x["risks"]) for x in out), unique_cards=len(seen_cards),
                                 low_confidence_units=sum(1 for x in out if x["status"] == "low_confidence"),
                                 risks_without_law=sum(1 for x in out for r in x["risks"] if not r["law"])),
                    units=out)

    def health(self):
        return dict(status="ok", mode=self.mode, model=self.model_info, tokenizer=self.tokenizer.name, as_of=self.as_of,
                    alt_law=self.alt_law.info() if self.alt_law else None,
                    law_policy=self.law_policy, law_note=self.law_note,
                    scenarios=self.scenarios.info() if self.scenarios else None,
                    controls=self.controls.info() if self.controls else None,
                    measure_actions=dict(version=self.actions_version, count=len(self.actions)),
                    build_seconds=self.build_seconds, cards=self.card_meta, searchable_cards=len(self.search_cards),
                    laws=[{k: d[k] for k in ("doc_id", "law_name", "effective_from", "file", "sha256", "articles")}
                          for d in self.docs],
                    law_units=len(self.units), law_units_in_force=len(self.law_allowed))

    def export_links(self):
        """카드–법령 연결 전체(검토용)."""
        return dict(as_of=self.as_of, mode=self.mode, model=self.model_info,
                    rule=dict(k=LINK_K, **self.rule), cards=self.card_meta,
                    links={cid: dict(nearest=[dict(x, locator=self.unit_by_id[x["unit_id"]]["locator"],
                                                   law_name=self.unit_by_id[x["unit_id"]]["law_name"]) for x in v["nearest"]],
                                     topic=v["topic"], card_cited=v["card_cited"]) for cid, v in self.links.items()})
