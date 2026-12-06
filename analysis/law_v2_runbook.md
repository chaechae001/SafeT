# 로컬 법령 매칭 v2 검증

[14문항 재검토와 화면 변경](results/law-v2-error-review/README.md)

[9장 수정 후 33문항 결과 및 팀 작업 기준](results/law-v2-reviewed/README.md)

저장소 루트에서 실행한다. 기준일과 카드 검색 모드, 토크나이저, 법령 원본은 양쪽 서버에서 동일하게 고정한다. 2026-11-26은 로컬 시연 설정이다. 발표 수치 재현에는 발표 당시에 사용한 설정이 필요하다.

## 준비 및 배치

Python 3.11에서 기존 검색 모듈 및 모델 의존성(torch, transformers, sentence-transformers, numpy, Kiwi)을 사용한다. EXAONE 3.5는 팀이 허용한 로컬 OpenAI 호환 서버로 제공한다. 배치 중단 시 성공한 조문 보강 문장은 캐시에서 재사용한다. 인용문 검증 실패 또는 모델 장애는 NO_LAW로 집계하지 않고 배치를 중단한다.

```powershell
py -3.11 -m ai.prepare_law_data --data docs/chroma --out .local/law-input --as-of 2026-11-26
py -3.11 -m ai.build_card_law_mapping --as-of 2026-11-26 --endpoint $env:EXAONE_CHAT_COMPLETIONS_URL --model $env:EXAONE_MODEL --cache .local/law-cache --threshold $env:LAW_DEV_THRESHOLD
```

임계치는 raw logit 단위다. 개발셋에서 임계치별 Top-1과 무근거 부착률을 측정하고 선택한다. 160문항을 최종 시험으로 사용할 때는 이 문항으로 임계치를 맞추지 않는다. 생성된 보강 문장은 검색에만 쓰고, 화면에는 검증을 통과한 원문 인용을 표시한다. 법적 적용에 대한 최종 판단은 검토자가 한다.

## 두 검색 서버 비교

v1 프로세스에는 SAFET_LAW_MAPPING_V2를 설정하지 않는다. v2 프로세스에만 해당 환경변수를 완성된 contracts/cards_law_mapping_v2.json의 절대 경로로 설정한다. v2 실행 시 추천표의 기준일을 명시한다. 예: `python -m ai.risk_law_search.server --law a --as-of 2026-11-26 --mode keyword --port 18121`. v1은 별도 포트에서 같은 기준일로 실행한다. 이후 시행본을 쓰려면 새 기준일로 추천표를 재생성하고 웹·검색 서버에 함께 배포한다. 법령 연결 이외의 설정은 동일하게 유지한다. 성능 검증을 통과한 뒤 개발 웹 앱의 SAFET_RISK_LAW_URL을 v2에 연결한다.

```powershell
py -3.11 analysis/evaluate_v2.py contracts/eval_gold_v2.json --v1 http://127.0.0.1:18120/api/analyze --v2 http://127.0.0.1:18121/api/analyze --report analysis/law-comparison.md
```

정답 JSON은 배열 또는 items 배열을 포함한 객체다. id(문항 ID), text, has_legal_basis(true/false/null), acceptable_law_ids(법령 원문의 항 단위 ID 배열)가 필요하다. 필요 시 voice_text, machines, photos(개수), target_card_id를 지정한다. 라벨 null은 정확도와 오부착률 분모에서 제외한다. 음성과 사진은 검색 모듈이 받는 전사·기기 입력을 사용한다. 이 P95는 /api/analyze 전체 왕복이며 녹음·사진 탐지·PDF 출력은 포함하지 않는다. v1이 법령 한 개만 제공하면 v1 Top-3도 실제로 노출한 한 개로 계산한다.

## 사용자 수정

법령 편집 버전을 올리기 전에 설정된 개발 DB에서 `python backend/run_local.py --authoring-rag --migrate --check`로 마이그레이션을 적용한다. SQL로 배포하는 환경에서는 `backend/migrations/law_feedback_logs_v2.sql`을 실행한다. 두 경로 모두 재실행할 수 있다. 적용 후 `SHOW COLUMNS FROM law_feedback_logs;`로 original_law_id, edit_kind, candidate_ids를 확인한다. 이후 웹을 배포하고 테스트 평가표에서 법령 교체·저장·재열기와 이력 1건 기록을 확인한다. 작성 중인 평가표의 위험 상세에서 관련 근거 → 관련 법령 선택·수정을 누른다. 추천이 있으면 최대 3개 중 하나를 눌러 저장한다. 빈 입력을 저장하면 원래 근거로 돌아간다. 직접 입력은 manual_text와 현재 revision을 보낸다. 직접 입력 창의 기존 전체 저장 경로도 같은 이력 테이블에 남긴다. 확정본은 읽기 전용이다.

## 12월 6일 로컬 A 평가표 재현

시연 기준일은 2026-11-26이다. 원문 3,406개와 기존 카드 105장, 차량 보강 카드 1장으로 계산했다. KURE 문서 벡터는 조각 ID와 본문 전체가 일치하는 기존 벡터를 썼다. 카드 쿼리는 실제 KURE, 재정렬은 bge-reranker-v2-m3, 원문 검증은 로컬 EXAONE 3.5 7.8B로 실행했다. 원문 전용 실험의 재정렬 임계치 0은 미보정 raw logit이다. 결과 개수는 정확도 측정값이 아니다.

저장소 루트에서 로컬 모델 실행 환경으로 아래 명령을 실행한다. CPU·GPU 메모리 경합을 줄이기 위해 순위 계산과 근거 판정이 별도 프로세스로 실행된다. 엔드포인트는 전체 프롬프트를 수용하고 JSON Schema 응답을 지원해야 한다.

```powershell
python -m ai.build_card_law_mapping --source-only --as-of 2026-11-26 --threshold 0 --model exaone3.5:7.8b --endpoint http://127.0.0.1:18135/v1/chat/completions --cache .local/law-cache
```

웹 백엔드와 v2 검색 서버 양쪽에 SAFET_LAW_MAPPING_V2를 추천표 절대 경로로 지정한다. 웹의 SAFET_RISK_LAW_URL은 v2 검색 서버를 가리켜야 한다. 검색 API의 rule.law_mapping_version=2를 확인한다. 두 환경에서 파일 경로가 다른 경우에도 추천표 SHA-256은 같아야 한다. 웹에서 검색 카드가 있는 작성 중 평가표를 열고 같은 시각의 웹 로그에 `법령 추천표를 사용할 수 없습니다`가 있는지 확인한다. 경고가 있으면 두 서버의 추천표와 원본 파일(줄바꿈 포함)을 검증한 뒤 같은 평가표를 다시 연다. 웹 `/health`는 프로세스 상태만 보여 준다. 기존 평가표의 기록은 사용자가 변경할 때까지 보존한다.

## 발표 지표 재현

- 입력부터 다시 검색하려면 프로젝트 루트에서 `python analysis/replay_card_law.py raw33.json --url http://127.0.0.1:18121/api/analyze --expect-version 2`를 실행한다. 채점 단위는 첫 위험카드에 붙은 법령의 문서·조이고, 공개 정답표의 허용 목록과 와일드카드를 적용한다.
- 기존 첫 위험카드를 고정한 연결표 비교는 `python -m analysis.audit_law_mapping --output audit-output`으로 실행한다. 검색 단계까지 포함한 지표와 분리해 기록한다.
- 발표 160문항의 위험별 정답·당시 판정 기준과 두 버전의 로컬 API를 확보하면 `python analysis/evaluate_v2.py gold.json --v1 http://127.0.0.1:18120/api/analyze --v2 http://127.0.0.1:18121/api/analyze --historical-a --report paired.md`를 실행한다. 주소는 예시다. 입력 ID, 위험별 허용 카드와 조문 ID, 평가일, 모델 및 토크나이저를 고정한다. 원 라벨이 조 단위이면 같은 시행본에서 허용되는 항 ID를 빠짐없이 변환하고 기존 채점기와 문항별로 대조한다. 이 도구는 160문항, 99/38 분모, A 정답 40건·오부착 25건이 재현되어야 리포트를 생성한다. 짝지은 위험이 v2에서 누락되면 해당 입력을 확인한다.
- 배포 전에 `backend/migrations/law_feedback_logs_v2.sql`을 적용한다. 기존 이력의 새 열은 NULL로 유지한다. 새 이력에는 원래 기본 후보 ID, 당시 후보 ID 목록, 선택한 ID와 최종 텍스트, 저장 경로(recommendation/manual/reset/기존 API의 catalog_selection)를 기록한다.

## RunPod 8021/8120 배포 리허설 (운영자 실행)

1. 같은 PR 커밋을 별도 웹 포트(예: 8023), 별도 검색 포트, 빈 테스트 DB에 배치한다. 웹과 검색 프로세스 각각의 환경에 같은 버전의 추천표 절대 경로를 `SAFET_LAW_MAPPING_V2`로 지정한다. 각 환경에서 `sha256sum "$SAFET_LAW_MAPPING_V2"` 결과를 비교한다.
2. 서버의 `start-web.sh`는 개발용 `run_local.py --migrate`를 실행하지 않는다. 웹을 전환하기 전에 테스트 DB에 접속해 `SELECT DATABASE();`로 대상 이름을 확인하고, 저장소 루트에서 연 MariaDB 클라이언트로 아래 두 줄을 실행한다. 기존 이력과 새 열(original_law_id, edit_kind), 후보 목록(candidate_ids)을 확인한다.

   ```sql
   SOURCE backend/migrations/law_feedback_logs_v2.sql;
   SHOW COLUMNS FROM law_feedback_logs;
   ```

3. 검색 시작 명령의 기존 모델·데이터·인덱스 옵션은 유지하고 A방식에 `--law a --as-of 2026-11-26`을 지정한다. 웹의 `SAFET_RISK_LAW_URL`은 검색 서버의 기본 URL(경로 없이)로 설정한다. 테스트 시에는 테스트 포트를 사용한다. 웹 내부 검색 엔진과 검색 서버는 같은 추천표의 as_of를 기본으로 사용한다. 기준일을 명시할 때는 두 프로세스의 RISK_LAW_AS_OF도 같은 날짜로 설정한다. 명시한 날짜와 추천표가 다르면 기동 오류로 처리한다. 2026-11-26 이후 시행 조문은 이 설정에서 제외된다. 기준일을 바꾸려면 해당 시행본으로 추천표를 재생성한다.
4. 합성 입력으로 검색 서버에 `POST /api/analyze` 후 응답의 `rule.law_mapping_version`이 2인지 확인한다. 웹에서 추천이 있는 평가표를 열고 웹 로그의 추천표 경고도 확인한다. 새 평가표에서 조치 미선택 → 선택·저장 → 재열기, 법령 교체 → 이력 기록 → 확정 → 휴대폰 QR로 한글 PDF 확인까지 진행한다. QR은 휴대폰에서 접근 가능한 웹 주소를 `SHARE_BASE_URL`로 사용한다.
5. 위험도 정책 승인과 리허설이 끝난 뒤 운영자는 DB 백업 및 복원 경로를 확인하고 같은 순서로 8021 대상 DB(리뷰 당시 `safet_single_261123`)와 8120을 전환한다. 실패하면 기존 웹·검색 프로세스 설정으로 복귀하고 새 이력은 보존한다.

### 시연에서 확인할 근거

작성 중인 항목의 관련 근거에서 적용 조문을 확인하고 수정할 수 있다. 확정 결과와 PDF에서는 최종 적용 법령을 확인한다. 입력 문장·검색 문헌 쪽수는 작성·확정 상세 화면에서 숨긴 상태다. 새 입력 기반 행은 생성 당시 판단 이유를 작성 스냅샷의 `authoring.row.input_rationale`에 보존한다. 화면의 위험도 설명은 현재 조치를 기준으로 계산한 이유를 사용한다. 이전 평가표에서 이미 덮인 설명은 소급 복구할 수 없다.
