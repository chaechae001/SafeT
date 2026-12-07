import unittest
from pathlib import Path

from ai.risk_law_search.engine import Engine, card_context_terms

ROOT = Path(__file__).resolve().parents[1]


class CardContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(ROOT / "docs/chroma", mode="keyword", tokenizer="regex",
                            as_of="2026-11-26", log=lambda message: None)

    def cards(self, text):
        return [risk["card_id"] for unit in self.engine.analyze(text=text)["units"]
                for risk in unit["risks"]]

    def test_delivery_context(self):
        for text, first in [("스쿠터 배달 중 안전모 미착용", "FOOD-01-H4"),
                            ("빗길 배달", "FOOD-01-H2")]:
            with self.subTest(text=text):
                cards = self.cards(text)
                self.assertEqual(cards[0], first)
                self.assertNotIn("FOOD-01-H1", cards)
        self.assertEqual(self.cards("배달 직원이 면허 없이 스쿠터를 몰아요")[0], "FOOD-01-H1")
        self.assertIn("FOOD-01-H1", self.cards("빗길에 무면허로 스쿠터 배달"))

    def test_wet_pedestrian_surface_requires_both_cues(self):
        for description in ("직원들이 젖은 통로를 걸어요", "빗물에 젖은 경사로를 뛰어서 지나갔어요"):
            self.assertIn("작업장 바닥 물기 미끄러짐 넘어짐", card_context_terms(description))
        for description in ("젖은 매트를 세척해요", "마른 매트를 밟아요",
                            "젖은 매트를 밟지 않고 지나가요", "비 오는 날 경사로에서 스쿠터를 타요"):
            self.assertNotIn("작업장 바닥 물기 미끄러짐 넘어짐", card_context_terms(description))

    def test_electrical_exposure_beats_shelf_and_floor(self):
        self.assertEqual(self.cards("냉장고 뒤 피복 벗겨진 선이 금속 선반에 닿아요")[0], "DAMAGED-WIRING")
        self.assertEqual(self.cards("세척 호스 물줄기가 바닥의 멀티탭 쪽으로 향해요")[0], "OPS-07-H4")
        self.assertNotIn("DAMAGED-WIRING", self.cards("피복이 벗겨지지 않은 전선을 선반에 놓아요"))
        self.assertFalse(card_context_terms("콘센트에서 멀리 떨어진 바닥으로 세척 호스 물줄기를 향해요"))

    def test_electrical_cards_link_to_electrical_assessment_controls(self):
        from ai.risk_law_search.scenario_map import ScenarioLinker

        linker = ScenarioLinker()
        for card in ("DAMAGED-WIRING", "OPS-07-H4"):
            with self.subTest(card=card):
                scenario = linker.for_card(card)
                self.assertEqual(scenario["scenario_id"], "ELECT")
                self.assertTrue(scenario["controls"])

    def test_lift_context(self):
        cards = self.cards("덤웨이터에 그릇을 너무 많이 실어요")
        self.assertEqual(cards[0], "FOOD-07-H2")
        self.assertFalse({"FOOD-07-C1", "OPS-22-C1", "FOOD-07-C2"}.intersection(cards))
        self.assertIn(self.cards("덤웨이터 출입문에 손이 끼였어요")[0],
                      {"OPS-22-C1", "FOOD-07-C2", "FOOD-07-H1"})

    def test_cart_and_manual_handling(self):
        for text in ("대차에 식자재를 높이 쌓아서 밀고 다녀요", "손수레를 밀어요"):
            cards = self.cards(text)
            self.assertIn(cards[0], {"FOOD-11-H2", "OPS-03-H3"})
            self.assertNotIn("FOOD-11-H1", cards)
        self.assertIn("FOOD-11-H1", self.cards("식자재를 직접 들어 올려 카트에 싣고 밀어요"))
        self.assertFalse(card_context_terms("대차 없이 무거운 쌀 포대를 혼자 들어 옮겨요"))

    def test_cart_secondary_case_requires_its_object(self):
        for desc in ("대차에 식자재를 높이 쌓아서 밀고 다녀요", "손수레를 밀고 있었던 것 같아요"):
            with self.subTest(desc=desc):
                self.assertNotIn("OPS-10-C1", self.cards(desc))
                self.assertIn(self.cards(desc)[0], {"FOOD-11-H2", "OPS-03-H3"})
        self.assertEqual(set(self.cards("대차에 식자재를 높이 쌓아서 밀고 다녀요")),
                         {"FOOD-11-H2", "OPS-03-H3"})
        self.assertIn("OPS-10-C1", self.cards("대차를 밀어요. 개수대 위 도마가 발등 위로 떨어졌어요"))

    def test_cart_use_denied_or_unknown_does_not_boost_transport(self):
        for desc in ("대차로는 옮기지 않고 직접 들어서 옮겨요", "카트로 밀었는지 잘 모르겠어요"):
            self.assertFalse(card_context_terms(desc))

    def test_falling_object_and_unconfirmed_handle(self):
        from ai.law_direct_duties import applicable_candidates
        candidate = {"rule": "falling_work_object", "id": "law:02@20260302:art14:p2"}
        for text in ("선반 가장자리에 걸쳐 놓은 그릇이 떨어져요",
                     "머리 위 찬장에서 용기를 꺼낼 때 아래가 보이지 않아요"):
            self.assertIn("KITCHEN-FALLING-OBJECT", self.cards(text))
            self.assertEqual(applicable_candidates([candidate], text), [candidate])
            self.assertFalse({"OPS-03-H4", "OPS-10-C1", "EDU-C3", "FOOD-04-C1"}.intersection(self.cards(text)))
        for text in ("그릇은 선반에 안전하게 보관해요", "박스를 발판으로 밟다가 사람이 떨어짐",
                     "겹쳐 둔 상자는 움직이지 않아요", "냄비 손잡이가 헐거워요"):
            self.assertEqual(applicable_candidates([candidate], text), [])
        self.assertEqual(self.cards("냄비 손잡이가 헐거워요"), ["KITCHEN-FALLING-OBJECT"])

    def test_unrelated_context(self):
        for text in ("비 오는 날 바닥을 닦아요", "대차에 짐을 너무 많이 실어요", "오토바이 헬멧을 쓰고 있어요"):
            with self.subTest(text=text):
                self.assertFalse(card_context_terms(text))


def test_v2_engine_defaults_to_mapping_date(monkeypatch):
    import json
    mapping = ROOT / "contracts/cards_law_mapping_v2.json"
    bundle = json.loads(mapping.read_text(encoding="utf-8"))
    monkeypatch.setenv("SAFET_LAW_MAPPING_V2", str(mapping))
    monkeypatch.delenv("RISK_LAW_AS_OF", raising=False)
    engine = Engine(ROOT / "docs/chroma", mode="keyword", tokenizer="regex", log=lambda _: None)
    assert engine.as_of == bundle["as_of"]
    assert engine.precomputed.keys() == bundle["cards"].keys()
