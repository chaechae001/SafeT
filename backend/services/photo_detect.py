"""03 기기 화면용 사진 기기 탐지. 평가표를 만들지 않고 표준 기기 이름 후보만 돌려준다."""
import sys
from pathlib import Path

from services import catalog_ai
from services.auth import AuthError

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 탐지 서버 설정이 없을 때는 오류 대신 비활성으로 알린다(사진은 첨부 자료로 유지).
UNCONFIGURED = {'DETECTOR_UNCONFIGURED', 'AI_UNCONFIGURED'}


def detect(photos):
    from ai.assessment_authoring.detection_adapter import DETECTOR_CLASSES, EQUIPMENT_IDS, EQUIPMENT_NAMES
    try:
        result = catalog_ai.detect_equipment([{'data': p.data, 'place': p.place} for p in photos])
    except AuthError as e:
        if e.code in UNCONFIGURED:
            return {'enabled': False, 'model': None, 'names': []}
        raise
    best = {}
    for hit in result.get('detections') or []:
        label = str(hit.get('detector_class') or hit.get('equipment') or '').strip()
        equipment_id = hit.get('equipment_id') or DETECTOR_CLASSES.get(label.casefold())
        if equipment_id not in EQUIPMENT_IDS:
            continue  # 표준 기기로 연결되지 않은 탐지는 화면 후보에서 뺀다.
        name = EQUIPMENT_NAMES[equipment_id]
        score = float(hit.get('confidence') or 0)
        if score > best.get(name, -1):
            best[name] = score
    names = sorted(best, key=lambda n: -best[n])
    return {'enabled': True, 'model': result.get('model'), 'names': names}
