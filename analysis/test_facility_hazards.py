import os
import unittest
from pathlib import Path
from unittest.mock import patch

from ai.facility_hazards import FACILITY_HAZARDS, observed_work_cards
from ai.law_direct_duties import applicable_candidates
from ai.risk_law_search.engine import Engine


ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("UNAVAILABLE-WALKWAY", "art22:p1", "직원 출입구 앞 적치물 때문에 사람이 지날 길이 없다",
     ("직원 출입구가 보수 중이지만 별도 통로를 확보했다", "직원이 통행로 폭을 재고 있다")),
    ("MISSING-BUILDING-FIRE-EQUIPMENT", "art243:p1", "새 작업장 건물의 소화설비가 빠져 있다",
     ("건물 소화설비가 빠져 있지 않다", "소화설비가 없는지 여부는 미확인이다")),
    ("INEFFECTIVE-EXHAUST-HOOD", "art72:p0", "유해 증기 발생원에서 후드가 멀리 있어 증기를 포집하지 못한다",
     ("증기 발생원에 설치된 후드의 포집 상태는 정상이다", "후드 디자인을 고른다")),
    ("UNSECURED-MACHINE-RESTART", "art92:p2", "세척하려고 기계를 멈춘 뒤 동료가 켤 수 있는 스위치에 잠금장치도 표지도 없다",
     ("기계 청소 중 동료가 켜지 못하도록 기동장치 잠금 완료", "작업 전 기계 표지를 읽는다")),
    ("UNPROTECTED-OPENING", "art43:p1", "작업발판 개구부의 덮개가 빠져 아래층으로 추락할 수 있다",
     ("개구부 덮개가 튼튼하게 설치되어 있다", "창고 바닥의 개구부 덮개가 없는지 알 수 없다", "바닥에 기름이 흘렀다")),
    ("EXPOSED-LIVE-PANEL", "art301:p1", "분전반에 드러난 충전부에 직원의 손이 닿는다",
     ("배전반의 충전부는 노출되지 않아 손이 닿지 않는다", "충전부가 노출되어 있지 않은 분전반을 작업자가 점검한다",
      "배전반 충전부가 노출됐지만 손이 닿을 수 없다", "배전반 이름표를 확인한다")),
    ("BLOCKED-EMERGENCY-EXIT", "art18:p0", "자재가 비상통로를 가로막아 대피가 불가능하다",
     ("비상구 앞은 막히지 않았다", "비상구 앞을 막지 않게 상자를 치웠다", "통로에 박스를 쌓아 넘어질 뻔했다")),
    ("UNGUARDED-FAN", "art127:p0", "송풍기 보호망이 빠져 날개에 손가락이 닿는다",
     ("선풍기 날개에 손이 닿지 않도록 보호망을 설치했다", "환풍기 덮개가 없어도 손이 닿을 수 없다", "후드가 고장 나서 연기가 안 빠진다")),
    ("UNSTABLE-STORED-LOAD", "art3:p2", "창고에 쌓은 자재가 한쪽으로 쏠려 통로 쪽으로 쓰러질 위험이 있다",
     ("자재를 낮게 쌓아 안정적으로 고정했다", "자재가 기울어 붕괴할 장소는 출입 금지 구역이다")),
    ("HOT-WORK-COMBUSTIBLES", "art241:p2", "용접 작업 중 불티가 바닥의 골판지에 튄다",
     ("용접 작업을 중단하여 불꽃이 종이에 닿지 않는다", "가연물을 모두 제거한 뒤 용접 불티가 빈 바닥에 떨어진다")),
    ("PRESSURIZED-MAINTENANCE", "art92:p4", "탱크에 잔압이 남아 있는데 덮개를 개방한다",
     ("잔압이 없는 탱크를 개방한다", "배관 압력을 해소한 후에 분리한다")),
)


class FacilityHazardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mapping = ROOT / "contracts/cards_law_mapping_v2.json"
        with patch.dict(os.environ, {"SAFET_LAW_MAPPING_V2": str(mapping)}):
            cls.engine = Engine(ROOT / "docs/chroma", mode="keyword", tokenizer="regex",
                                as_of="2026-11-26", log=lambda *_: None)

    def test_specific_observations_return_the_card_and_paragraph(self):
        for card, paragraph, observation, _ in CASES:
            with self.subTest(card=card):
                risk = self.engine.analyze(text=observation)["units"][0]["risks"][0]
                self.assertEqual(risk["card_id"], card)
                self.assertEqual(risk["law"]["id"], "law:02@20260302:" + paragraph)
                self.assertEqual([c["id"] for c in risk["law_candidates"]], [risk["law"]["id"]])
                options = risk["current_options"] + risk["improvement_options"]
                self.assertEqual(len({o["id"] for o in options}), 6)
                self.assertTrue(all(o["origin_card"] == card and not o["selected"] for o in options))

    def test_unconfirmed_or_different_hazards_do_not_inherit_these_references(self):
        for card, paragraph, _, negatives in CASES:
            mapping = self.engine.precomputed[card]["candidates"]
            for text in negatives:
                with self.subTest(card=card, text=text):
                    self.assertFalse(FACILITY_HAZARDS[card].matches(text))
                    self.assertEqual(applicable_candidates(mapping, text), [])
                    rows = self.engine.analyze(text=text)["units"][0]["risks"]
                    self.assertNotIn(card, [risk["card_id"] for risk in rows])

    def test_input_specific_paragraphs(self):
        for text, expected in (
            ("정비 중인 기계의 기동 스위치에 잠금장치와 표지판이 없다", "art92:p2"),
            ("돌아가는 컨베이어의 이물질을 손으로 제거한다", "art92:p1"),
            ("찬장에 놓인 냄비가 기울어 바로 밑의 직원에게 떨어진다", "art14:p1"),
        ):
            with self.subTest(text=text):
                # Isolate paragraph selection from the earlier card-retrieval stage.
                card = "KITCHEN-FALLING-OBJECT" if expected.startswith("art14") else "FOOD-08-H2"
                entries = applicable_candidates(self.engine.precomputed[card]["candidates"], text)
                self.assertEqual(entries[0]["id"], "law:02@20260302:" + expected)

    def test_freight_trip_exception_and_numeric_limits(self):
        cases = (
            ("덤웨이터에 직원이 타고 음식을 배달했다", "제86조제6항", True),
            ("수리 직원이 덤웨이터에 타고 점검했다", "제86조제6항", False),
            ("화물용 엘리베이터 허용하중 80kg인데 95kg을 싣고 올라갔다", "제135조", True),
            ("화물용 엘리베이터 허용하중 80kg인데 80kg을 싣고 올라갔다", "제135조", False),
            ("화물용 엘리베이터 허용하중 80kg인데 65kg을 싣고 올라갔다", "제135조", False),
            ("화물용 엘리베이터 허용하중 80kg인데 95kg은 싣지 않았다", "제135조", False),
            ("혼합기 투입구는 덮개가 없지만 이미 정지한 상태여서 손이 움직이는 날에 닿지 않는다", "제87조제9항", False),
        )
        for text, locator, expected in cases:
            with self.subTest(text=text):
                units = self.engine.analyze(text=text)["units"]
                citations = [law["locator"] for u in units for r in u["risks"] for law in r["law_candidates"]]
                if expected:
                    self.assertEqual(units[0]["risks"][0]["law"]["locator"], locator)
                else:
                    self.assertNotIn(locator, citations)

    def test_corridor_lighting_uses_measured_illuminance(self):
        self.assertIn("FOOD-03-H2", observed_work_cards("급식실 복도 조도를 재니 48럭스였다", set()))
        for text in ("복도 조도는 75럭스다", "교육자료에 통로 조도 기준 예시로 40럭스를 적었다",
                     "복도 조명은 40럭스에서 100럭스로 개선됐다"):
            self.assertNotIn("FOOD-03-H2", observed_work_cards(text, set()))

    def test_ventilation_failure_keeps_general_card_ranking(self):
        risk = self.engine.analyze(text="후드가 고장 나서 연기가 잘 안 빠져요")["units"][0]["risks"][0]
        self.assertEqual(risk["card_id"], "OPS-18-C1")
        self.assertEqual(risk["law"]["id"], "law:02@20260302:art72:p0")
