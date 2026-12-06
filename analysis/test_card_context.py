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

    def test_lift_context(self):
        cards = self.cards("덤웨이터에 그릇을 너무 많이 실어요")
        self.assertEqual(cards[0], "FOOD-07-H2")
        self.assertFalse({"FOOD-07-C1", "OPS-22-C1", "FOOD-07-C2"}.intersection(cards))
        self.assertIn(self.cards("덤웨이터 출입문에 손이 끼였어요")[0],
                      {"OPS-22-C1", "FOOD-07-C2", "FOOD-07-H1"})

    def test_unrelated_context(self):
        for text in ("비 오는 날 바닥을 닦아요", "대차에 짐을 너무 많이 실어요", "오토바이 헬멧을 쓰고 있어요"):
            with self.subTest(text=text):
                self.assertFalse(card_context_terms(text))
