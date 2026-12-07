"""03 기기 화면 사진 탐지 API의 매핑·중복·미설정 처리를 모의 탐지 결과로 검사한다(실제 모델 호출 없음)."""
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT))
from ai.assessment_authoring.detection_adapter import DETECTOR_CLASSES, EQUIPMENT_NAMES
from schemas.assessment import DetectEquipment, Photo
from services import photo_detect
from services.auth import AuthError

IMG = 'data:image/png;base64,iVBORw0KGgo='
PHOTOS = [Photo(name='주방.png', place='주방', data=IMG)]
LABELS = list(DETECTOR_CLASSES.items())


def fake(monkeypatch, result=None, error=None):
    def run(photos):
        if error:
            raise error
        return result
    monkeypatch.setattr(photo_detect.catalog_ai, 'detect_equipment', run)


def test_maps_labels_and_keeps_max_confidence(monkeypatch):
    (label_a, id_a), (label_b, id_b) = LABELS[0], next(x for x in LABELS if x[1] != LABELS[0][1])
    fake(monkeypatch, {'model': 'mock', 'detections': [
        {'detector_class': label_a.upper(), 'confidence': 0.4},
        {'detector_class': label_b, 'confidence': 0.7},
        {'equipment_id': id_a, 'confidence': 0.9},
    ]})
    out = photo_detect.detect(PHOTOS)
    assert out == {'enabled': True, 'model': 'mock', 'names': [EQUIPMENT_NAMES[id_a], EQUIPMENT_NAMES[id_b]]}


def test_drops_unmapped_labels(monkeypatch):
    fake(monkeypatch, {'model': 'mock', 'detections': [{'detector_class': 'not a kitchen thing', 'confidence': 0.99}]})
    assert photo_detect.detect(PHOTOS)['names'] == []


@pytest.mark.parametrize('code', ['DETECTOR_UNCONFIGURED', 'AI_UNCONFIGURED'])
def test_unconfigured_is_disabled_not_error(monkeypatch, code):
    fake(monkeypatch, error=AuthError(503, code, '미설정'))
    assert photo_detect.detect(PHOTOS) == {'enabled': False, 'model': None, 'names': []}


def test_detector_failure_is_raised(monkeypatch):
    fake(monkeypatch, error=AuthError(503, 'DETECTOR_FAILED', '실패'))
    with pytest.raises(AuthError) as e:
        photo_detect.detect(PHOTOS)
    assert e.value.code == 'DETECTOR_FAILED'


def test_schema_limits_photo_count():
    with pytest.raises(ValidationError):
        DetectEquipment(photos=[])
    with pytest.raises(ValidationError):
        DetectEquipment(photos=[{'name': 'a.png', 'data': IMG}] * 7)
    assert len(DetectEquipment(photos=[{'name': 'a.png', 'data': IMG}] * 6).photos) == 6
