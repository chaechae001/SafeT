import os
import unittest
from pathlib import Path
from unittest.mock import patch

from ai.facility_hazards import FACILITY_HAZARDS
from ai.law_direct_duties import applicable_candidates
from ai.risk_law_search.engine import Engine


ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ("UNPROTECTED-OPENING", "art43:p1", "작업발판 개구부의 덮개가 빠져 아래층으로 추락할 수 있다",
     ("개구부 덮개가 튼튼하게 설치되어 있다", "창고 바닥의 개구부 덮개가 없는지 알 수 없다", "바닥에 기름이 흘렀다")),
    ("EXPOSED-LIVE-PANEL", "art301:p1", "분전반에 드러난 충전부에 직원의 손이 닿는다",
     ("배전반의 충전부는 노출되지 않아 손이 닿지 않는다", "충전부가 노출되어 있지 않은 분전반을 작업자가 점검한다",
      "배전반 충전부가 노출됐지만 손이 닿을 수 없다", "배전반 이름표를 확인한다")),
    ("BLOCKED-EMERGENCY-EXIT", "art18:p0", "자재가 비상통로를 가로막아 대피가 불가능하다",
     ("비상구 앞은 막히지 않았다", "비상구 앞을 막지 않게 상자를 치웠다", "통로에 박스를 쌓아 넘어질 뻔했다")),
    ("UNGUARDED-FAN", "art127:p0", "송풍기 보호망이 빠져 날개에 손가락이 닿는다",
     ("선풍기 날개에 손이 닿지 않도록 보호망을 설치했다", "환풍기 덮개가 없어도 손이 닿을 수 없다", "후드가 고장 나서 연기가 안 빠진다")),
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

    def test_ventilation_failure_keeps_general_card_ranking(self):
        risk = self.engine.analyze(text="후드가 고장 나서 연기가 잘 안 빠져요")["units"][0]["risks"][0]
        self.assertEqual(risk["card_id"], "OPS-18-C1")
        self.assertEqual(risk["law"]["id"], "law:02@20260302:art72:p0")
