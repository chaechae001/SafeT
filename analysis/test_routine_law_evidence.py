import os
import unittest
from pathlib import Path
from unittest.mock import patch

from ai.law_direct_duties import lacks_field_observation
from ai.risk_law_search.engine import Engine

ROOT = Path(__file__).resolve().parents[1]
# The observed halves are independently labelled benchmark inputs Q01, Q02 and Q04.
CASES = [
    ("N005", "오늘은 정리정돈에 신경 쓴다", "오늘은 정리정돈에 신경 썼지만",
     "주방 바닥에 물이 고여 있어서 지나다니다 미끄러질 뻔했어요", "art3:p1"),
    ("N036", "복도에서 천천히 다니자는 이야기를 했다", "복도에서 천천히 다니자는 이야기를 했는데",
     "통로에 박스를 쌓아 둬서 자주 걸려 넘어질 것 같아요", "art22:p1"),
    ("N043", "점심시간 전 준비 상태를 확인한다", "점심시간 전 준비 상태를 확인해 보니",
     "가스 냄새가 나는데 배관 밸브가 오래됐어요", "art232:p1"),
]


class RoutineEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"SAFET_LAW_MAPPING_V2": str(ROOT / "contracts/cards_law_mapping_v2.json")}):
            cls.engine = Engine(ROOT / "docs/chroma", mode="keyword", tokenizer="regex",
                                as_of="2026-11-26", log=lambda *_: None)

    def test_routine_alone_and_with_observations(self):
        for case, routine, joined, observed, law in CASES:
            field = "law:02@20260302:" + law
            for text, expected in (
                (routine, [None]), (observed, [field]),
                (routine + ". " + observed, [None, field]), (observed + ". " + routine, [field, None]),
                (joined + " " + observed, [None, field]),
            ):
                with self.subTest(case=case, text=text):
                    units = self.engine.analyze(text=text)["units"]
                    self.assertEqual(len(units), len(expected))
                    for unit, citation in zip(units, expected):
                        self.assertTrue(unit["risks"])
                        if citation:
                            self.assertEqual(unit["risks"][0]["law"]["id"], citation)
                        else:
                            self.assertTrue(all(not risk["law_candidates"] for risk in unit["risks"]))

    def test_hold_depends_on_what_was_checked_or_reported(self):
        for text in ("작업 전에 준비 상황만 점검했어요", "주방에서 조심해서 걷자고 했습니다",
                     "내일은 청결에 더 신경을 쓰겠습니다"):
            self.assertTrue(lacks_field_observation(text), text)
        for text in ("배달용 승용차의 차량용 소화기 설치 상태를 확인한다",
                     "바닥 물기에 미끄러진 뒤 정리정돈에 신경 쓴다",
                     "복도에서 천천히 다니자고 했지만 비상구 앞에 상자가 쌓여 문을 열 수 없다",
                     "준비 상태를 확인하는 중에 끊어진 배선을 발견했다"):
            self.assertFalse(lacks_field_observation(text), text)
