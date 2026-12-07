"""검색 카드별 작업·시나리오 연결. 저장할 등급 기준은 서비스가 보유한 스냅샷을 사용한다."""
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def search_profiles():
    path = Path(__file__).resolve().parents[2] / "contracts/catalog_risk/search-card-scenarios.json"
    return json.loads(path.read_text(encoding="utf-8"))
