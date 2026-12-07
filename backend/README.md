> 최신 EXAONE/SAM 연결 규격과 4096토큰 제한: [Elice 연결 검토](../docs/implementation/elice-connection.md).

# 백엔드

입력 기반 평가의 사진 입력과 검색 근거를 화면·DB까지 연결하는 실행 방법과 계약은
[검색 근거의 화면·DB 연결](../docs/implementation/authoring-rag-local-integration.md)을 참고한다.

저장소 루트에서 `python -m pytest backend/unit_tests/test_authoring_rag_adapter.py -q`를 실행하면 모의 모델 응답으로 길이 잘림 복구와 재시도를 확인할 수 있다.

목표 환경은 Python 3.11·FastAPI·MariaDB입니다. 현재는 폴더와 안내만 있으며 실행할 API 서버·DB 연결 코드는 없습니다.

| 경로 | 역할 |
|---|---|
| [routers/](routers/README.md) | 기능별 API 입구 |
| [services/](services/README.md) | 업무 처리·규칙 |
| [models/](models/README.md) | DB 테이블 정의 |
| [schemas/](schemas/README.md) | 요청·응답 형식 |

구현 시 `main.py`에 앱 시작, `database.py`에 DB 연결을 추가합니다.
실행 코드·패키지·환경변수·DB 초기화·변경 이력·검사 방법은 해당 구현 PR에 기록합니다.

기본정보·현장입력·기기·초안 생성·저장·확정은 기능별 파일로 나눌 수 있습니다.
공통 평가표 ID·상태·JSON을 먼저 합의하고 같은 테이블·공통 형식 변경은 조율합니다.

- 관련 요청마다 사용자·사업장 접근 권한을 확인합니다.
- 업로드 형식·크기 제한은 구현 전에 정합니다.
- AI 실행 실패·대기·정보 부족을 구분합니다.
- AI 원본 결과와 사용자 확인값은 구분해서 저장합니다.
- API 키·DB 비밀번호는 프런트엔드에 전달하지 않습니다.

연결 전 [데이터 형식 초안](../contracts/README.md)을 검토합니다. 세부 담당자는 Issue에서 정합니다.

## MariaDB 연결 (2026-11-16 추가)

로컬 Docker의 MariaDB에 연결하는 코드만 추가했습니다. 화면(프런트엔드)과 API 연결은 아직 하지 않았습니다.

| 파일 | 역할 |
|---|---|
| `database.py` | `.env`에서 접속 정보를 읽어 SQLAlchemy 엔진·세션을 만듭니다. |
| `main.py` | FastAPI 앱 시작점. `GET /health/db`로 연결 상태를 확인합니다. |
| `check_db.py` | 터미널에서 연결과 테이블 정의서 V1.1의 테이블 19개를 확인합니다(데이터는 읽지 않음). |
| `.env.example` | 환경변수 예시. 복사해서 `.env`를 만듭니다. |
| `requirements.txt` | 패키지 목록과 용도 주석 |

### 처음 설정 (저장소 루트, Windows)

```bash
# 1. 가상환경과 패키지
python -m venv backend\.venv
backend\.venv\Scripts\python -m pip install -r backend\requirements.txt

# 2. 환경변수: 복사한 뒤 backend\.env 의 DB_PASSWORD 를 채웁니다
copy backend\.env.example backend\.env

# 3. 연결 확인
backend\.venv\Scripts\python backend\check_db.py
```

### API 서버 실행

```bash
cd backend
.venv\Scripts\python -m uvicorn main:app --reload --port 8001
# 확인: http://localhost:8001/health/db  ·  API 문서: http://localhost:8001/docs
```

프런트엔드 확인 서버가 8000번을 쓰므로 API는 8001번으로 띄웁니다.

### 주의

- `.env`와 `.venv/`는 `.gitignore`에 있어 GitHub에 올라가지 않습니다. 비밀번호는 `.env`에만 적습니다.
- 접속 오류가 나도 응답과 로그에 비밀번호·접속 주소를 출력하지 않습니다.
- 이 PC에 Python 3.11이 없어 3.12로 확인했습니다. 목표 환경(3.11)에서는 아직 실행하지 않았습니다.
- `requirements.txt`는 한글 주석 때문에 BOM이 있는 UTF-8로 저장했습니다. BOM이 없으면 Windows pip가 cp949로 읽다가 실패합니다.

## 회원가입 API (2026-11-16 추가)

화면설계서 07쪽 A02(이메일 → 인증 코드 → 비밀번호 → 이름)의 백엔드 API입니다. 화면과의 연결은 아직 하지 않았습니다.

| 메서드·경로 | 하는 일 | 주요 오류 |
|---|---|---|
| `POST /auth/signup/code` `{email}` | 인증 코드 6자리를 만들어 메일로 보냅니다. | 409 이미 가입, 429 60초 안 재요청, 503 메일 설정 없음, 502 발송 실패 |
| `POST /auth/signup/code/verify` `{email, code}` | 가장 최근 코드와 비교합니다. | 400 요청 없음·만료·불일치(n/5), 429 5번 틀림 |
| `POST /auth/signup` `{email, password, name}` | 인증을 마친 이메일만 가입합니다. | 400 미인증·인증 후 30분 경과, 409 이미 가입 |

### 규칙 (2026-11-16 결정)

- 인증 코드: 숫자 6자리, 5분 뒤 만료, 5번 틀리면 다시 요청, 재요청은 60초 뒤부터
- 비밀번호: 8자 이상, bcrypt 해시로 `user.pw`에 저장. 인증 코드는 SHA-256 해시로만 저장합니다.
- 인증을 마친 뒤 30분 안에 가입을 마쳐야 합니다.
- 이미 가입한 이메일은 인증 요청 단계에서 안내합니다(설계서 07쪽).
- 오류 응답은 임시 형식 `{"detail": {"code": "...", "message": "..."}}`입니다. 공통 오류 형식은 [contracts](../contracts/README.md)에서 합의 후 맞춥니다.
- ORM 모델은 합의 전이라(`models/README.md`) 테이블은 SQL로 직접 다룹니다.

| 위치 | 파일 |
|---|---|
| `routers/` | `auth.py`(회원가입 API), `health.py`(DB 상태 확인) |
| `schemas/` | `auth.py`(요청·응답 형식과 입력 검사) |
| `services/` | `auth.py`(회원가입 규칙), `mailer.py`(SMTP 메일 발송) |
| `tests/` | `test_auth.py`(회원가입 테스트 16개), `conftest.py` |

### 메일 발송 설정

`backend/.env`의 `SMTP_*` 값을 채웁니다(설명은 `.env.example`). Gmail은 계정 비밀번호가 아니라 앱 비밀번호를 씁니다.
값이 비어 있으면 인증 요청이 503(`MAIL_NOT_CONFIGURED`)을 돌려주고 DB에 아무것도 저장하지 않습니다.

### 테스트

```bash
cd backend
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
```

- 로컬 MariaDB(`.env`)를 씁니다. 연결이 안 되면 테스트를 건너뜁니다.
- 메일은 실제로 보내지 않고 가짜 발송 함수로 확인합니다.
- `@test.invalid` 테스트 이메일로 만든 행은 테스트가 끝나면 지웁니다.
- 실제 SMTP 발송은 메일 계정 설정 후 직접 확인해야 합니다(아직 미확인).

## 화면 연결 · CORS (2026-11-16 추가)

- 회원가입 화면(`frontend/pages/login.html#v-signup`)이 위 회원가입 API를 부릅니다(`frontend/js/api.js`, `login.js`).
- 화면(8000번)과 API(8001번)는 포트가 달라, `main.py`에서 화면 주소만 허용합니다(CORS).
  - 허용 주소는 `.env`의 `FRONTEND_ORIGINS`(쉼표 구분)이고, 비우면 `http://localhost:8000,http://127.0.0.1:8000`입니다.
- 함께 띄우기 (터미널 2개, 저장소 루트 기준)

```bash
# 1) API 서버
cd backend
.venv\Scripts\python -m uvicorn main:app --reload --port 8001

# 2) 화면 서버
python -m http.server 8000 --directory frontend
# → http://localhost:8000/pages/login.html#v-signup
```

- 테스트에 CORS 허용·차단 확인 2개를 추가해 회원가입 테스트는 모두 18개입니다.

## 로그인 API · JWT (2026-11-16 추가)

| 메서드·경로 | 하는 일 | 주요 오류 |
|---|---|---|
| `POST /auth/login` `{email, password}` | 비밀번호(bcrypt)를 확인하고 토큰(JWT)과 `has_workplace`(사용 중인 사업장 유무)를 돌려줍니다. | 401 `LOGIN_FAILED`, 503 `AUTH_NOT_CONFIGURED` |
| `GET /auth/me` (헤더 `Authorization: Bearer <토큰>`) | 현재 로그인한 사용자와 `has_workplace`를 돌려줍니다. | 401 `LOGIN_REQUIRED`, `TOKEN_EXPIRED` |

- 로그인 방식은 토큰(JWT, HS256)으로 결정했습니다(2026-11-16).
  - 로그인이 필요한 API는 `routers/auth.py`의 `current_user` 의존성으로 사용자를 확인합니다.
- 로그인에 실패하면 "이메일 또는 비밀번호가 맞지 않아요" 한 가지로만 안내합니다. 가입되지 않은 이메일도 비밀번호 비교 시간을 같게 맞춥니다.
- 사업장 유무는 `workplaces.use_yn`이 `'Y'`(또는 비어 있음)인 행이 있는지로 판단합니다. 삭제한 사업장(`'N'`)은 세지 않습니다.
- `.env` 설정
  - `JWT_SECRET`: 서명용 비밀키. 32자 이상이어야 하며, 없으면 로그인이 503으로 실패합니다. 사람·PC마다 다르게 만들고 공유하거나 커밋하지 않습니다.
    만드는 방법: `backend\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"`
  - `JWT_EXPIRE_MINUTES`: 토큰 유효 시간(분). 기본 480분(8시간)입니다.
- 화면은 토큰을 `sessionStorage`에 보관합니다. 탭을 닫으면 로그아웃되므로 로그인 유지 기능은 없습니다(설계서 07쪽).
- 테스트: `tests/test_login.py` 11개 추가, 전체 29개입니다. 사업장이 있는 경우는 테스트용 업종·사업장을 만들었다가 지웁니다.
- 아직 없는 것: 다른 화면의 로그인 확인(로그인 안 하면 로그인 화면으로 보내기), 토큰 만료 후 원래 화면 복구(설계서 07쪽), 로그인 실패 횟수 제한(설계서에 규칙 없음).
  - 이 중 로그인 확인과 만료 후 복구는 화면 쪽에서 만들었습니다(`frontend/js/README.md`). 실패 횟수 제한은 아직 없습니다.

## 사업장 API (2026-11-16 추가)

화면설계서 08~09쪽 B01(목록)·B02(등록)·B02-E(수정)·삭제입니다. 모두 로그인이 필요합니다.

| 메서드·경로 | 하는 일 |
|---|---|
| `GET /biz-categories` | 업종 목록 (`biz_category`) |
| `GET /biz-categories/{biz_code}/machines` | 업종별 기기 (`machine_category`, `use_yn='Y'`만) |
| `GET /workplaces` | 내 사업장(`use_yn='Y'`만), 보유 기기, 작성 중 평가표 수(`draft_count`) |
| `GET /workplaces/{work_no}` | 사업장 한 곳 (수정 화면용) |
| `POST /workplaces` `{workplace, biz_code, machine_codes[], custom_machines[]}` | 등록 (201, `work_no`) |
| `PUT /workplaces/{work_no}` `{workplace, machine_codes[], custom_machines[]}` | 수정. 업종은 바꿀 수 없습니다. |
| `DELETE /workplaces/{work_no}` | 삭제 = `use_yn='N'`(204). 사업장·기기·평가표 행은 지우지 않습니다. |

- 남의 사업장이나 삭제한 사업장은 조회·수정·삭제할 수 없습니다. 둘 다 404(`WORKPLACE_NOT_FOUND`)로 답합니다.
- 기기
  - 선택한 업종에 없는 기기, 사용 안 함 기기는 400(`INVALID_MACHINE`)입니다.
  - 직접 추가 기기는 `workplace_machine.machine_code = NULL`로 저장합니다.
  - 앞뒤 공백을 정리하고 같은 이름은 합칩니다. 업종 목록에 있는 이름이면 그 기기로 저장합니다.
- 수정하면 보유 기기를 통째로 바꿉니다. 이미 작성한 평가표의 기기 기록(`eval_machine`)에는 영향이 없습니다.
- 기준 데이터(`biz_category`, `machine_category`)는 API로 만들지 않습니다. DB에 직접 넣습니다(현재 로컬: 치킨 `CHK` 1개, 기기 18개).
- 테스트: `tests/test_workplaces.py` 12개 추가, 전체 41개입니다. 테스트용 업종·기기를 따로 만들고 끝나면 지우므로 실제 기준 데이터는 건드리지 않습니다.

## 내 평가표 목록 API (2026-11-16 추가)

`GET /evals?tab=C&start=YYYY-MM-DD&end=YYYY-MM-DD&work_no=&page=1` · 로그인 필요 · 화면설계서 10쪽 H01

- 탭 (같은 평가표가 여러 탭에 나올 수 있음. 05쪽, 36쪽 2번 "임시 처리"를 따름)

  | tab | 조건 |
  |---|---|
  | `W` 작성 중 | `eval_status = 'W'` |
  | `C` 확정 (기본) | `eval_status IN ('C','S','A')` (확정된 평가표 전체) |
  | `S` 서명 완료 | `sign_end_dt`가 있음 |
  | `A` 조치 완료 | `eval_status = 'A'` |

- 기간: 평가일(`eval_dt`) 기준이며 시작일·종료일을 모두 포함합니다. 시작일이 종료일보다 늦으면 400(`INVALID_PERIOD`)입니다.
- 사업장: 내 평가표만 봅니다. 삭제한 사업장의 평가표도 계속 보입니다(08쪽).
- 휴지통(`del_yn='Y'`)은 뺍니다. 10개씩, 평가일 최근 순입니다.
- 응답: `{items[], total, page, size}`
  - 각 평가표에는 사업장명, 평가일, 작성자, 상태, 서명이 필요한 참여 근로자 수(`member_count`)와 서명한 수(`signed_count`)가 들어 있습니다.
  - `signed_count`는 `eval_sign`에서 `signer_type='WO'`이고 `sign_yn='Y'`인 사람 수입니다.
- 빈 값(`work_no=` 등)을 보내면 422가 나옵니다. 화면은 빈 값을 보내지 않습니다.
- 테스트: `tests/test_evaluations.py` 7개 추가, 전체 48개입니다. 테스트 정리 순서를 평가표 → 사업장 → 업종으로 고쳤습니다.
- 확인 필요: 참여 근로자가 0명인 확정 평가표는 '서명하기'만 표시합니다(서명 필요 인원 규칙이 설계서에 없음).

## 비밀번호 재설정 API (2026-11-16 추가)

화면설계서 07쪽에는 '비밀번호 재설정' 링크만 있어서, 규칙은 2026-11-16에 이렇게 정했습니다.

| 메서드·경로 | 하는 일 |
|---|---|
| `POST /auth/password/code` `{email}` | 가입한 이메일이면 6자리 코드를 메일로 보냅니다. 가입하지 않은 이메일도 같은 응답을 주고, 메일·기록은 남기지 않습니다. |
| `POST /auth/password/code/verify` `{email, code}` | 코드를 확인합니다. 가입 안 함과 요청 안 함은 구분하지 않고 `CODE_MISMATCH`로 답합니다. |
| `POST /auth/password/reset` `{email, password}` | 인증 후 30분 안에 새 비밀번호를 저장합니다(bcrypt, 8자 이상). |

- 코드 규칙(6자리·5분·5회·60초)과 메일 발송은 회원가입과 같습니다. 메일 제목은 "[Safe-T] 비밀번호 재설정 인증 코드"입니다(`mailer.send_code(purpose="reset")`).
- 회원가입과 같은 `email_verifications` 테이블을 쓰며, 용도 칸이 없어서 아래처럼 구분합니다.
  - 계정을 만든 뒤(또는 마지막으로 비밀번호를 바꾼 뒤, `COALESCE(upt_dt, ins_dt)`)에 보낸 코드만 재설정에 인정합니다.
  - 그래서 회원가입 때 인증한 기록이나 이미 쓴 재설정 코드로는 비밀번호를 바꿀 수 없습니다.
- 재설정하면 기존 로그인을 모두 끝냅니다.
  - 토큰에 비밀번호 버전(`pwv` = `user.upt_dt` 초)을 넣고, 버전이 다르면 401(`LOGIN_REQUIRED`, "비밀번호가 바뀌어 다시 로그인해 주세요.")로 답합니다.
  - 이 변경 전에 발급한 토큰은 한 번 다시 로그인해야 합니다.
  - 주의: 나중에 이름 수정 등으로 `user.upt_dt`를 바꾸면 그때도 로그아웃됩니다. 그런 기능을 만들면 비밀번호 변경 시각 칸을 따로 두는 것이 좋습니다.
- 테스트: `tests/test_password_reset.py` 9개 추가, 전체 57개입니다.

## 보완: 일회용 인증 토큰 (2026-11-16)

검토에서 나온 문제를 고쳤습니다.
- 이전에는 가입·재설정이 '그 이메일에 인증 완료 기록이 있는지'만 봤습니다. 그래서 주인이 코드를 확인한 뒤 30분 안에 이메일만 아는 다른 사람이 가입하거나, 비밀번호를 바꿔 계정을 가로챌 수 있었습니다.
- 이미 인증된 이메일은 틀린 코드로 확인해도 성공으로 답했습니다.

바뀐 동작:
- **코드 확인 성공:** `POST /auth/signup/code/verify`, `/auth/password/code/verify`가 `{verified, verify_token}`을 돌려줍니다.
  - `verify_token`은 무작위 32바이트입니다. 원문은 저장하지 않고 해시만 `email_verifications.auth_code`에 `vt:`를 붙여 넣습니다. DB 구조는 바뀌지 않습니다.
- **가입·재설정:** `POST /auth/signup`, `/auth/password/reset`에 `verify_token`이 꼭 있어야 합니다(없으면 422).
  - 맞지 않으면 400(`INVALID_VERIFY_TOKEN`)으로 답합니다.
  - 쓰면 `auth_code='used'`로 바꿔 한 번만 쓸 수 있습니다. 조건부 UPDATE라 같은 토큰으로 동시에 보내도 한 번만 성공합니다.
- **이미 확인한 코드를 다시 확인:** 맞는 코드든 틀린 코드든 400(`CODE_ALREADY_USED`)으로 답하고, 토큰을 다시 주지 않습니다.
- 테스트 6개를 추가해 전체 63개입니다. 다른 사람이 끼어들어 가입·재설정하는 경우, 토큰 재사용, 인증 후 틀린 코드를 확인합니다.

## 평가표 API 규칙: 서버 소유자 확인 필수 (2026-11-16 결정)

- 화면은 평가표 번호를 주소(`?eval=`)에 드러내지 않습니다(`frontend/js/README.md`). 하지만 이것은 번호를 바꿔 보는 가벼운 시도를 줄이는 정도입니다. 번호는 요청에 실려 가고 개발자 도구로 바꿀 수 있습니다.
- 그래서 평가표 번호(`eval_no`)를 받는 모든 API는 **반드시 서버에서 소유자를 확인합니다.**
  - 대상: 상세 조회, 저장, 확정, 삭제, 서명, 공유, 엑셀 등
  - `eval_mst.email = 로그인한 사용자`(`current_user`)인 평가표만 다룹니다.
  - 남의 평가표, 휴지통의 평가표(목적에 따라)는 사업장 API와 같이 404로 답합니다. 남의 것인지 아닌지 구분해서 알려 주지 않습니다.
  - 평가표에 딸린 행(`eval_dtl`, `eval_action`, `eval_member`, `eval_sign` 등)을 다룰 때도 상위 평가표의 소유자를 먼저 확인합니다.
  - 각 API 테스트에 "다른 사용자의 평가표 번호로 요청 → 404" 경우를 꼭 넣습니다(`tests/test_workplaces.py`의 남의 사업장 테스트 참고).
- `eval_no`는 1씩 늘어나는 번호라 옆 번호를 짐작하기 쉽습니다. 추측하기 어려운 번호로 바꾸려면 테이블에 칸을 추가해야 하므로 팀 결정 후 진행합니다.

## 자동 테스트 안전장치 (2026-11-16 추가)

`tests/`는 저장소에 함께 두는 자동 테스트입니다. `.env`가 가리키는 DB에 테스트 데이터(`@test.invalid` 이메일, `T`로 시작하는 임시 업종 등)를 넣었다가 지웁니다. 그래서 아래 둘 중 하나일 때만 실행됩니다.

- DB 이름이 `_test`로 끝남 (예: `DB_NAME=safeT_test`). 테스트 전용 DB를 따로 둘 때 권장합니다.
- `.env` 또는 환경변수에 `ALLOW_DB_TESTS=1`. 개인 로컬 DB를 그대로 쓸 때만 씁니다.

둘 다 아니면 DB에 연결하지 않고 전부 건너뜁니다(`63 skipped`). 팀 공용·운영 DB를 가리키는 `.env`로는 실행하지 않습니다.

```bash
cd backend
# 개인 로컬 DB(safeT)에서 한 번만 돌릴 때 (PowerShell)
$env:ALLOW_DB_TESTS="1"; .venv\Scripts\python -m pytest -q; Remove-Item Env:ALLOW_DB_TESTS
```

위의 "### 테스트" 실행 방법은 이 조건을 갖춘 뒤에 동작합니다.

새 A방식 평가표에는 시나리오의 기준 조치 전체를 미선택 후보로 제시하며 입력에서 발견한 조치를 먼저 보여 줍니다. 처음 신호등은 확인된 조치 0개의 기준 등급입니다. 점주가 이미 실시 중인 조치를 선택해 저장하면 현재 등급을 다시 계산합니다. 선택한 개선대책은 개선 후 예상 등급에만 반영합니다.

## API·화면 함께 실행

`python backend/run_local.py --demo --migrate` (저장소 루트).
법령 편집을 배포하기 전에는 대상 개발 DB에서 `python backend/run_local.py --authoring-rag --migrate --check`를 실행합니다. 이 명령은 이력 테이블을 생성하거나 기존 이력을 보존하며 필요한 열을 추가합니다. [법령 편집 검증 순서](../analysis/law_v2_runbook.md)를 따라 추천 교체와 재열기를 확인할 수 있습니다.
기존 개인 개발 DB와 `.env`를 확인하고 평가표 추가 필드를 적용한 뒤 API·화면 서버를 실행합니다.
설정만 검사하려면 `--check`를 추가합니다. [실행·검사 안내](../docs/implementation/assessment-authoring.md#pc에서-한-번에-실행).

## 문서 다운로드 (위험성평가 결과서 PDF · 2026-11-17)

`GET /evals/{eval_no}/report` · 로그인 필요 · 내 평가표만(남의 것·휴지통은 404).

- 결과: `application/pdf` 첨부 파일. 파일 이름은 `평가명_위험성평가결과서.pdf`, 작성 중이면 `_미확정`이 붙습니다.
- 작성 중(W) 평가표도 내려받을 수 있고, 문서에 '미확정본'으로 표시합니다. demo로 만든 평가표는 '시험용 합성 자료'로 표시합니다.
- 요청할 때마다 새로 만듭니다. `eval_report`에 파일을 저장하는 부분은 파일 보관 위치가 정해진 뒤 연결합니다.
- 코드: `services/report_service.py`(값 모으기·PDF), `templates/report.html`(문서 모양), `routers/report.py`(API).
  참고 원본은 `dev_docs/report_service.py`, `dev_docs/report.html`(WeasyPrint 기준)입니다.
- PDF 엔진은 **xhtml2pdf**입니다. pip 설치만으로 Windows·Linux에서 같이 동작합니다(WeasyPrint는 Windows에 GTK가 필요).
- **한글 폰트가 필요합니다.** Windows는 맑은 고딕을 자동으로 씁니다. Linux 서버는 `apt install fonts-nanum`을 하거나, `.env`의 `REPORT_FONT_REGULAR`·`REPORT_FONT_BOLD`에 TTF 경로를 넣습니다. `.otf`(Noto CJK 등)는 읽지 못합니다. 폰트가 없으면 503 `REPORT_FONT_MISSING`을 돌려줍니다.
- 참고 원본과 다른 점: 가능성×중대성 판단 기준표와 가능성·중대성 열은 뺐습니다(판정 기준 팀 결정 전). '판단 필요'는 따로 세고 낮은 위험으로 보지 않습니다.

검사 (DB 없이):

```powershell
backend\.venv\Scripts\python -m pytest backend/unit_tests/test_report.py -q
```

## 참여자 서명 (SIGN · 2026-11-17)

로그인 필요 · 내 평가표만 · 확정(C·S·A)된 평가표에서만 동작합니다(작성 중이면 409 `EVAL_NOT_CONFIRMED`).

| 메서드·경로 | 설명 |
|---|---|
| GET /evals/{eval_no}/signs | 참여 근로자별 서명 여부·시각, 서명 수. 서명 이미지는 내려주지 않습니다 |
| POST /evals/{eval_no}/signs | `{member_no, confirm: true, sign_img: "data:image/png;base64,..."}` 저장 후 갱신된 현황 |

- 저장 위치: `eval_sign`(`signer_type='WO'` 참여 근로자, `confirm_yn='Y'`, `sign_yn='Y'`, `sign_img`, `sign_dt`).
- 참여 근로자마다 한 번만 저장합니다. 저장한 서명은 정정할 수 없습니다(다시 보내면 409 `ALREADY_SIGNED`).
- 전원이 서명하면 `eval_mst.sign_end_dt`를 기록하고 상태를 C → S(서명 완료)로 바꿉니다. 조치 완료(A)는 그대로 둡니다.
- 서명 이미지는 PNG data URL만 받습니다(약 220KB 이하). 문서 다운로드 PDF의 서명 칸에 이 이미지가 들어갑니다.
- 코드: `routers/sign.py`, `services/sign.py`, `schemas/sign.py`. 테스트: `tests/test_sign.py`(DB 필요).

## 개발 화면 서버 캐시 끔 (2026-11-17)

`run_local.py`의 화면 서버(8000번)를 `python -m http.server` 대신 `backend/dev_static_server.py`로 띄웁니다.
기존 서버는 캐시 금지 헤더가 없어, 브라우저가 고친 JS 대신 예전 파일을 그대로 쓰는 일이 있었습니다(서명이 화면에만 표시되고 저장되지 않음).
새 서버는 `Cache-Control: no-store`를 보내 항상 새 파일을 줍니다. 개발 확인 전용이며 운영 배포에는 쓰지 않습니다.
직접 띄울 때: `python backend/dev_static_server.py 8000 --directory frontend`

## 결과 공유 (SHARE · 2026-11-17)

참여자 전원이 서명한(`sign_end_dt` 있음) 확정 평가표만 공유할 수 있습니다(아니면 409 `SIGN_NOT_DONE`).

| 메서드·경로 | 로그인 | 설명 |
|---|---|---|
| GET /evals/{eval_no}/share | 필요 | 지금 쓸 수 있는 링크(없으면 `share: null`) |
| POST /evals/{eval_no}/share | 필요 | 링크가 없으면 만들고, 있으면 그대로 돌려줍니다(평가표당 1개, 7일) |
| POST /evals/{eval_no}/share/reissue | 필요 | 이전 링크를 막고 새 링크를 발급합니다 |
| POST /evals/{eval_no}/share/stop | 필요 | 공유 중지. 이전 링크는 바로 열리지 않습니다 |
| GET /share/{token} | 없음 | 받는 사람 화면용 평가표 정보 |
| GET /share/{token}/pdf | 없음 | 공유본 PDF. 다운로드 횟수만 +1 |

- 없는 링크, 중지된 링크, 만료된 링크는 모두 410 `SHARE_EXPIRED`("링크가 만료되었어요. 보낸 분께 다시 요청해 주세요.")로 같게 답합니다.
- 링크를 만들 때 `eval_report`에 공유본 기록(`sign_yn='N'`)을 남기고, `eval_share`에 토큰(24자 임의값)·만료일(7일)을 저장합니다.
- 공유본 PDF에는 서명 원본 이미지를 넣지 않고 서명 여부·시각만 표시합니다(화면설계서 29·30쪽). 내 평가표의 '문서 다운로드'는 서명 이미지를 포함합니다.
- 링크 주소는 `.env`의 `SHARE_BASE_URL`(받는 사람 화면 주소) 뒤에 `?t=토큰`을 붙여 만듭니다. QR 코드도 같은 주소로 서버에서 만듭니다(`segno`, SVG).
  휴대폰으로 QR을 찍어 보려면 `SHARE_BASE_URL`을 PC 내부 IP 주소로 바꾸고, 화면·API 서버도 그 주소로 열려 있어야 합니다.
- 링크를 열거나 내려받은 것은 결과 확인·서명으로 기록하지 않습니다.
- 코드: `routers/share.py`, `services/share.py`. 테스트: `tests/test_share.py`(DB 필요).

## DB 기준 평가

`python backend/run_local.py --catalog --migrate`로 실행합니다. 현재 조치와 개선대책 선택을 같은 함수로 계산하며 개선 후 값은 예상 결과입니다.

## 위험요인·법령 검색 모듈 연결 (catalog_rls_v1 · 2026-11-20)

DB 기준 평가(`catalog_v1`)의 시나리오 찾기를 위험요인·법령 검색 모듈(`ai/risk_law_search`)로 바꾼 생성 모드입니다.
입력 글·음성 전사문 → 위험 카드 → 카드에 연결된 시나리오 → 평가표 행. 위험도 계산·저장·확정은 DB 기준 평가와 같은 코드를 씁니다.

```powershell
# 화면(8000)·API(8001)·검색 모듈(8020)을 한 번에 실행. 처음 한 번은 --migrate
backend\.venv\Scripts\python backend/run_local.py --risk-law --migrate
# 시험용: 검토 전 자동 대책–기준 조치 연결도 위험도 계산에 반영
backend\.venv\Scripts\python backend/run_local.py --risk-law --auto-controls
```

- 검색 서버가 이미 8020에서 실행 중이면 그 서버를 그대로 쓰고, 없으면 함께 실행합니다(Ctrl+C로 같이 종료).
- 검색 모듈은 백엔드와 다른 패키지를 씁니다(`ai/risk_law_search/requirements.txt`). 그 패키지가 설치된 python을 `SAFET_RISK_LAW_PYTHON`으로 지정할 수 있고, 없으면 PATH의 `python`을 씁니다.

- 검색 서버 주소는 `SAFET_RISK_LAW_URL`(기본 `http://127.0.0.1:8020`), 응답 대기 시간은 `SAFET_RISK_LAW_TIMEOUT`(초, 기본 60)입니다.
- 위험도 정책: 신규 평가표는 **FOOD-3LEVEL-1.2**([합의 문서](../docs/implementation/risk-development-agreement.md)). `--migrate`가 1.1 카탈로그를 보존한 채 1.2 카탈로그(`contracts/catalog_risk/catalog-food-3level-1.2.json`)를 추가 적재합니다. 기존 1.1 평가표는 저장 당시 정책으로 계산합니다.
- 행의 현재 안전조치·개선대책은 시나리오 1.2 기준 조치로 구성합니다(각 3개 먼저 표시, 나머지는 '남은 조치 보기'). 생성 시 체크 0개 기준으로 계산하고, 저장할 때마다 서버가 체크한 기준 조치 ID로 다시 계산합니다. 확정에는 현재 조치 1개 이상 또는 '현재 조치 없음' 선택과 확인 대기 처리가 필요합니다('목록 전체 확인' 체크는 요구하지 않음).
- 카드 추천 문장은 `ai/risk_law_search/measure_control_map.json`에서 검토 완료(`confirmed`)로 연결된 경우 해당 기준 조치를 앞에 둡니다. 미확정 추천·직접 추가 대책은 저장하되 계산에서 제외하고 화면에 사유를 표시합니다.
- 위험 카드·입력 문장·법령 후보는 행의 참고 정보(`catalog_state.risk_law`)로 저장해 화면에 '작성자 확인'으로 보여 줍니다. 정식 법령 칸과 PDF에는 넣지 않습니다.
- 사업장 등록 기기(`workplace_machine`)도 검색어로 보냅니다. 기기에서만 나온 위험은 평가표 행으로 만들지 않고 **확인 대기**(`eval_mst.authoring_snapshot.rls_pending`)에 둡니다. 담당자가 `POST /evals/{번호}/pending-rows`(`decision`: `add` 실제 작업·행 추가 | `dismiss` 하지 않는 작업·제외)로 처리하며, 확인 대기가 남으면 확정할 수 없습니다. 이 저장 칸 때문에 `--migrate`가 `20261119_authoring_snapshot.sql`을 함께 적용합니다. 사진 탐지 결과는 아직 보내지 않습니다.
- 검사: `python -m pytest backend/unit_tests/test_risk_law.py backend/unit_tests/test_catalog_policy.py -q`(DB 없음), `backend/tests/test_risk_law_flow.py`(테스트 DB 필요). 실제 검색 서버 연동은 `backend/tests/live_risk_law_smoke.py`(명시 실행, 파일 안내 참고).
- 설계·확인 필요 사항: [연결 기록](../ai/risk_law_search/service-connect-20261120.md)

## 공동 위험 카드 DB

카드 원본 JSONL과 기기·위험요인 ID 대조표를 함께 적재합니다. 표의 기기 ID와 시나리오 ID는 기존 주 계약의 값을 사용합니다.

| 테이블 | 한 행의 단위 | 주요 열 |
| --- | --- | --- |
| `risk_card` | 근거 카드 한 건 | `evidence_id` 기본 키, 원본 `card_id`, 종류, 제목, 출처 코드·쪽, 검토 상태, 원본 JSON, 위험 태그, 미확정 시나리오 참조 |
| `risk_card_equipment` | 기기와 카드 한 쌍 | `equipment_id` + `evidence_id` 기본 키 |
| `risk_card_scenario` | 기존 시나리오와 카드 한 쌍 | `scenario_id` + `evidence_id` 기본 키 |

카드의 작업 정보, 설명, 대책, 대책 출처, 법령명은 `card_data`에 원본 구조로 보존합니다.
신규 카드는 `pending`으로 적재합니다. `NEW:`, `HOLD:`, `REF` 값은 미확정 참조에 담습니다. 법령명은 원본의 참고 값입니다.
카드와 연결은 근거 탐색용이며 기존 평가 카탈로그, 법령 레지스트리, 모델 입력에는 자동 반영하지 않습니다.

기존 `backend/.env`의 MariaDB 설정을 사용합니다. 저장소 루트에서 승인된 원본 경로를 지정합니다.
적재 명령이 [마이그레이션](migrations/20261119_risk_cards.sql)을 적용한 뒤 카드와 연결을 한 트랜잭션으로 저장합니다.
같은 자료를 다시 실행하면 신규 행이 생기지 않습니다. 같은 근거 ID의 원본이나 연결이 다르면 해당 적재를 중단합니다.

```powershell
python backend/import_risk_cards.py --cards "risk_card_data.md" --id-table "261119_기기_위험요인_ID표_v1_DR.md"
```

카드 열람 권한이 있는 팀 환경에서 `SAFET_RISK_CARDS_ENABLED=1`을 설정합니다. 로그인 후 `GET /rag/risk-cards?equipment_id=EQ_FRYER` 또는 `GET /rag/risk-cards?scenario_id=FRY`로 확인합니다. 두 조건을 함께 주면 둘 다 일치하는 카드를 반환합니다. 카드는 준비된 원본에서 적재하며 저장소에는 스키마와 코드만 둡니다.

가져오기 검사는 `python -m pytest backend/unit_tests/test_risk_card_import.py -q`로 실행합니다.

## AI 공통 기준 연결

`python backend/run_local.py --ai --migrate` 실행 및 서버 설정·테스트는
[AI 연결 통합](../docs/implementation/ai-integration.md)을 따른다.


### 실제 EXAONE 텍스트 초안 검사

`tests/live_text_ai_smoke.py`는 일반 자동 테스트에 포함되지 않으며, 명시 실행 시 실제 모델에 합성 텍스트와 서비스 프롬프트·카탈로그 후보를 전송합니다. 사진·SAM·SMTP는 사용하지 않습니다.
서버 AI 설정 및 이름이 `_test`로 끝나는 격리 DB 환경변수를 준비한 뒤 저장소 루트에서 실행합니다. 운영 DB는 사용하지 않습니다.

```powershell
$env:SAFET_RUN_LIVE_TEXT_TEST = "1"
python -m pytest backend/tests/live_text_ai_smoke.py -q
Remove-Item Env:SAFET_RUN_LIVE_TEXT_TEST
```

명확한 튀김 작업과 실제 사용 여부가 불분명한 사례를 검사합니다. 위험 후보·질문·조치 목록 저장, 답변 반영, 현재 위험도와 개선 후 예상 위험도 분리, 확정·재조회까지 검사하고 테스트 계정 자료를 정리합니다.
외부 모델 응답에 따라 실패할 수 있으므로 일반 회귀 테스트와 구분합니다. API 키는 `.env` 또는 서버 환경변수에만 설정합니다.

실제 실행 결과와 미해결 사항: [사진 없는 실제 AI 검토](../docs/implementation/live-text-ai-review-20261118.md).


### AI 실패 후 화면 복구 검사

격리 `_test` DB 환경에서 `python backend/unit_tests/browser_catalog_smoke.py --ai-fixture`를 명시 실행합니다(Playwright·Edge 필요). 외부 AI 대신 모의 응답을 사용하지만 로컬 API·DB·공통 계산·브라우저는 실제 실행합니다. 모델 요청 실패, 토큰 계수 실패, 입력 한도 초과 뒤 답변과 문서 보존 및 재시도·확정까지 검사합니다.

팀 영향 범위: [화면·문서 담당자 인계와 오프라인 검증](../docs/implementation/team-handoff-20261118.md).

## 평가표 삭제·휴지통 (H02 · C02 · 2026-11-17)

로그인 필요 · 내 평가표만 · **작성 중(W) 평가표만** 삭제할 수 있습니다(확정·서명된 평가표는 409 `EVAL_LOCKED`, 법정 기록 보존).

| 메서드·경로 | 설명 |
|---|---|
| DELETE /evals/{eval_no} | 휴지통으로 옮깁니다(`del_yn='Y'`, `del_dt`). 내 평가표 목록·편집 화면에서 빠집니다 |
| GET /trash | 휴지통 목록과 남은 일수(`days_left`). 30일 지난 평가표는 이때 영구 삭제합니다 |
| POST /trash/{eval_no}/restore | 복원(`del_yn='N'`). 이전 입력 그대로 작성 중으로. 30일이 지났으면 410 `TRASH_EXPIRED` |
| DELETE /trash/{eval_no} | 영구 삭제. 복원할 수 없습니다 |

- 영구 삭제는 평가표와 딸린 행(`eval_action`, `eval_file`, `risk_event`, `eval_share`, `eval_sign`, `eval_report`, `eval_dtl`, `eval_machine`, `eval_member`)을 참조 순서대로 지웁니다.
- 30일 자동 삭제는 별도 예약 작업 없이 휴지통 목록을 열 때(그리고 만료된 평가표를 복원하려 할 때) 실행합니다. 운영에서 정확한 시점이 필요하면 예약 작업을 따로 둡니다.
- 코드: `routers/trash.py`, `services/trash.py`. 테스트: `tests/test_trash.py`(DB 필요).

## 휴지통 만료 삭제·복원 동시 요청 (2026-11-18)

휴지통 목록을 열 때 하는 만료 삭제(`services/trash.py` `_purge_expired`)가 만료 대상을 `FOR UPDATE`로 잠그면서 고릅니다.
전에는 잠그지 않고 골라서, 만료 경계에서 복원과 겹치면 복원 성공 응답이 나간 평가표가 지워지거나(innodb_snapshot_isolation OFF: 이전 MariaDB·MySQL) 목록이 1020 오류로 실패했습니다(ON: MariaDB 11.6.2+ 기본).
지금은 복원이 먼저 커밋되면 만료 삭제에서 빠지고, 만료 삭제가 먼저 잠그면 복원은 기다렸다가 404를 받습니다.
검사: `tests/test_trash.py`의 `test_만료_경계_*` (두 DB 연결, snapshot isolation ON·OFF 각각).


## 8010 관문 연결

`SAFET_AI_GATEWAY_URL`을 설정하면 텍스트·사진 모두 같은 관문과 `SAFET_AI_API_KEY`를 사용합니다. 현재 관문은 토큰 계수 경로가 없어 초안 생성이 차단됩니다. [확인 결과와 서버 보완 사항](../docs/implementation/gateway-integration-20261118.md)을 참고하세요.

## 웹앱 단일 포트 배포

저장소 루트에서 아래 명령을 실행합니다. `backend/.env`에 MariaDB와 평가 모드를 설정합니다.

```sh
python backend/run_local.py --check
python -m uvicorn serve_web:app --app-dir backend --host 127.0.0.1 --port 8021 --root-path /proxy/8021
```

엘리스의 `/proxy/8021/`에서 화면을 열고 `/proxy/8021/api/`로 API를 호출합니다. 직접 접속하는 환경에서는 `--root-path`를 생략합니다. 배포 확인에 쓰는 `SAFET_REVIEW_COMMIT`에는 배포한 커밋 SHA를 넣습니다.

상태 확인은 `/health`, DB 확인은 `/api/health/db`입니다. `SHARE_BASE_URL`에는 같은 외부 주소의 `/pages/share-download.html`을 설정합니다. 사진·음성 기반 평가를 쓰면 `SAFET_ASSESSMENT_MODE=authoring_rag_v1`과 기존 `SAFET_AI_GATEWAY_URL`을 설정합니다.

같은 평가에 팀 법령 검색을 연결하려면 `SAFET_RISK_LAW_URL`에 내부 검색 서버 주소를 설정합니다. 사진 분석에서 확인한 기기는 이번 평가의 검색에 사용합니다. 사진·음성 분석에서 확인한 행과 같은 위험 ID에는 법령 후보를 표시합니다. 등록 기기에서 검색된 위험은 미평가 행으로 추가합니다. 미등록 기기나 글·음성 검색에서만 나온 위험은 확인 대기에 표시합니다. 확실한 미사용 기기는 검색에서 제외합니다. 작성자는 검색으로 추가된 행을 초안에서 제외할 수 있습니다.

추가 행은 해당 입력 기반 평가표와 같은 카탈로그 버전을 사용합니다. 작성자가 현재 조치를 확인하면 위험도를 계산합니다. 검색이 실패하면 새 평가표 저장을 중단합니다. 입력 기반 평가만 쓰는 배포에서는 검색 주소를 비워 둡니다.

## 동시 저장·AI 잠금·사진 캐시 보완

초안 생성·위험 추가·질문 답변은 DB 읽기 트랜잭션 종료 후 AI를 호출하고 저장 직전에 변경 여부를 다시 확인합니다. 사진 탐지 결과는 기존 상태 JSON에 보관하여 같은 사진을 반복 호출하지 않습니다. 관련 검사는 격리 `_test` DB에서 `python -m pytest backend/tests/test_ai_review_regressions.py backend/unit_tests/test_catalog_ai.py -q`로 실행합니다. 모의 AI를 사용하며 실제 서버를 호출하지 않습니다.

[변경 범위와 검토 사항](../docs/implementation/review-fixes-20261118.md)

N02·N08 문맥 확장 설정·검수: [설명](../docs/implementation/n02-n08-context-expansion.md). 환경변수 SAFET_RAG_CONTEXT_DIR을 지정하면 별도 검수 문맥을 추가하고, 미설정 시 기존 검색을 유지합니다.

## 로그인 화면 보완 · 게스트 로그인 · 개발용 메일 보관함 (UX-002 · 2026-11-21)

| 항목 | 내용 |
|---|---|
| 비밀번호 규칙 | 회원가입·재설정 새 비밀번호는 영문 대문자·소문자·숫자·특수문자를 모두 넣어 8자 이상(`schemas/auth.py` `check_password`). 아니면 422. 로그인은 규칙을 검사하지 않아 기존 계정은 그대로 로그인합니다. |
| 게스트 로그인 | `POST /auth/guest` `{key}`. `.env`의 `SAFET_GUEST_KEY`(24자 이상)와 같으면 `SAFET_GUEST_EMAIL`(기본 `guest@safe-t.invalid`) 계정으로 토큰 발급. 계정이 없으면 임의 비밀번호 해시로 만들어 비밀번호 로그인은 불가. 키가 없으면 404 `GUEST_DISABLED`, 틀리면 401 `GUEST_KEY_INVALID`. 게스트 데이터는 시연자가 함께 씁니다. |
| 게스트 QR | 화면 주소 `login.html#g=<키>`(키는 # 뒤라 서버·프록시 기록에 남지 않고, 화면이 읽자마자 주소에서 지움). QR 그림: `backend\.venv\Scripts\python backend/make_guest_qr.py --base <login.html 주소>` → `backend/.venv/guest-qr.png`. 키를 바꾸면 이전 QR은 무효. |
| 개발용 메일 보관함 | SMTP가 비어 있고 `SAFET_DEV_MAIL_OUTBOX`(폴더)가 있으면 인증 메일을 보내지 않고 그 폴더에 저장합니다. `http://localhost:8001/dev/outbox`(이 PC 요청만, 5초 자동 새로 고침)에서 코드를 확인합니다. 운영·공용 서버에서는 비워 둡니다. |
| 개발용 화면 서버 | `dev_static_server.py`: 4xx·5xx에 `frontend/pages/error.html`(같은 상태 코드, 요청 깊이에 맞춘 `<base>`), POST 등 405, 폴더 목록 대신 404, `/` → `pages/login.html`(상대 주소). |

검사(_test DB): `DB_NAME=<이름>_test`로 `python -m pytest tests -q` → 163개 통과(새 `tests/test_ux001_auth.py` 포함, 2026-11-21). `unit_tests` 102개 통과.
배포 서버(nginx 뒤 `/proxy/8022/`)는 저장소 밖 설정이라 오류 페이지·루트 이동은 배포 담당이 같은 방식으로 연결해야 합니다.

## 위험 항목 1개 삭제 · 결과서 표시 정리 (UX-005·007 · 2026-11-21)

- `POST /evals/{eval_no}/items/{eval_dtl_no}/delete` `{revision}` · 로그인 필요 · 작성 중(W) 평가표만, revision 일치, 이 평가표의 항목만. 입력 기반(input_based) 평가표는 409. 항목의 조치·항목 첨부를 함께 지우고 revision을 올린 뒤 평가표 상세를 돌려줍니다(휴지통 없음). 테스트: `tests/test_ux005_remove_item.py`.
- 결과서 PDF(`templates/report.html`): 1쪽 상태 도장과 평가 개요의 '판정 방식' 줄을 뺐습니다(화면수정요청 30·31). 미확정본 경고는 그대로입니다.

## 03 기기 직접 추가 · 목록 위험 항목 수 (UX-017 · 2026-11-22)

- `POST /evals`에 선택 칸 2개 추가(없어도 예전처럼 동작):
  - `add_machine_codes`: 사업장 업종 기기 코드, 최대 100개
  - `add_custom_machines`: 직접 적은 기기 이름, 50자·최대 30개
- 추가한 기기는 이번 평가표에만 들어갑니다(`eval_machine`). 사업장 기기(`workplace_machine`)는 바뀌지 않습니다.
- 위험요인 검색(`catalog_rls_v1`의 `risk_law.analyze`)과 다른 생성 모드의 기기 문맥에 등록 기기와 함께 들어갑니다.
- 처리 규칙:
  - 업종에 없는 코드는 400 `INVALID_MACHINE`입니다.
  - 업종 기기와 이름이 같으면 그 기기로 합칩니다.
  - 등록 기기와 같거나 중복인 기기는 한 번만 넣습니다.
- `GET /evals` 카드에 `item_count`(위험 항목 `eval_dtl` 수)를 추가했습니다. 읽기 전용이고 DB 구조 변경은 없습니다.
- 테스트: `tests/test_ux017_machines.py`(4개). 전체 `tests`+`unit_tests` 275 passed(격리 `_test` DB, 2026-11-22).

## 결과서 PDF 개편 (UX-020 · 2026-11-22)

- `templates/report.html`: A5 세로(휴대폰 폭에서 읽기 쉽게), 위험 항목마다 카드(현재 안전조치 회색 · 개선대책 파랑 상자), Safe-T 색·로고(`templates/report-logo.png`).
- 관련 법령: `eval_dtl.law`가 비면 일반 평가표의 검색 후보(`catalog_state.risk_law.law.candidate`)를 "자동 검색 후보 · 적용 여부는 작성자가 확인" 문구와 함께 표시.
- UX-021(2026-11-23): 카드가 한 쪽씩 차지하던 문제 수정(항목 4건 6쪽 → 3쪽). 카드는 여백 없는 `page-break-inside: avoid` 묶음으로만 감싸고 카드 사이 간격은 별도 요소로 둠(묶음에 padding을 주면 xhtml2pdf가 카드마다 새 쪽으로 넘김). 현재 안전조치·개선대책 좌우 배치, 요약 한 줄·개요 2열.
- 검사: `python -m pytest backend/unit_tests/test_report.py -q`(8개).


## 내 평가표 확정 탭 (UX-022 · 2026-11-23)

- 사용자 결정: 확정 탭에는 서명이 끝나지 않은 확정 평가표만(`eval_status='C' AND sign_end_dt IS NULL`). 서명 완료는 서명 완료 탭에만. `services/evaluations.py` `TAB_WHERE`, 테스트 `tests/test_evaluations.py`.

## 관련 법령 후보 (UX-023 → UX-024 되돌림 · 2026-11-23)

- `services/risk_law._law`: 검색 서버의 주제 일치 1순위(`law`)만 후보로 쓴다. 없으면 후보 없음(화면 '찾지 못함'). UX-023에서 넣었던 카드 연결 법령·검색 1순위 대체는 무관한 조문이 붙어 되돌렸다. 유사 법령 검색은 추후 백엔드 법령 검색 작업. 이미 만든 평가표에 저장된 후보는 그대로다. 검사 `unit_tests/test_risk_law.py`.
- 화면 CSS·JS 주소 버전: 파일을 바꾸면 `frontend/pages/*.html`의 `?v=` 값을 새 날짜로 바꿔 휴대폰 캐시를 무효화한다(UX-025에서 `20261125`).

## 등록 기기 위험 · 카드 제목 (UX-024 · 2026-11-23)

- 등록 기기: `catalog_rls_v1` 초안 생성 때 `risk_law.split_pending(items, 등록 기기 이름)`. 사업장 등록 기기(03 기기에서 '사업장 보유 기기에도 추가'를 고른 기기 포함)에서 나온 위험은 첫 초안부터 일반 행(`risk_law.card.machine_kind='registered'`, 출처 배지 '등록 기기' 유지). 이번 평가에만 추가한 미등록 기기(사진 탐지·직접 추가)에서만 나온 위험은 지금처럼 확인 대기(`machine_kind='unregistered'`)이고 확정 전에 추가·제외해야 한다. 같은 위험은 `rows()`가 한 행으로 합친다. 예전 평가표에 저장된 대기 항목은 그대로 동작한다.
- 내 평가표 카드 제목: 화면에서만 '평가일 연도 2자리 + 사업장명'(예: 26년 이어드림치킨 당산점). 저장된 평가표 이름은 그대로. 연간·반기 구분 값은 넣지 않음(2026-11-23 결정, DB 변경 없음).
- 검사: `tests/test_risk_law_flow.py::test_rls_registered_machine_risk_is_row_from_first_draft`, `unit_tests/test_risk_law.py`.

## 초안 생성 중 사업장 기기 변경 (UX-025 · 2026-11-23)

- `services/assessment.create`: 분석 뒤 잠금 단계에서 사업장 이름·업종이 바뀐 경우만 `409 WORKPLACE_CHANGED`. 기기 목록만 바뀐 경우(같은 사업장의 다른 초안이 '사업장에도 저장')는 막지 않고, 이 평가표에는 분석에 쓴 기기를 남긴다. '사업장에도 저장'은 그사이 이미 들어온 같은 기기(코드 또는 이름)를 다시 넣지 않는다. 검사 `tests/test_risk_law_flow.py::test_ux025_machine_list_change_during_analysis_keeps_draft`.

## E5 혼합 검색 (선택)

입력 기반 평가가 켜진 백엔드에서만 쓰는 기능입니다. E5는 작업 문장과 위험 후보의 의미 유사도를 계산합니다. 기기 보유나 검색 점수만으로 일반 위험 행을 만들지 않습니다.

1. 백엔드 Python 3.11 환경에 PyTorch의 CPU 패키지와 추가 의존성을 설치합니다. 아래 명령은 저장소 루트에서 실행합니다.
   ```sh
   python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
   python -m pip install -r backend/requirements-authoring-e5.txt
   ```
2. `SAFET_ASSESSMENT_MODE=authoring_rag_v1`과 기존 AI 관문을 설정합니다. `SAFET_AUTHORING_E5_MODEL_DIR`에는 준비한 E5 모델의 로컬 폴더를 지정합니다. 백엔드는 시작할 때 모델과 색인을 로드합니다. 패키지나 모델 경로가 잘못되면 시작 로그를 확인합니다. 변수를 비우면 기존 작성 경로를 사용합니다. 이 변수를 설정하면 `SAFET_NEGATION_JUDGE=exaone`은 쓰지 않습니다. 형태소 규칙으로 판정하지 못한 미사용 진술은 작업 미확인으로 남습니다.
3. 검색 후보는 평가표당 한 번의 모델 생성 호출로 확인합니다. 답변에 포함되지 않았거나 작업 근거 검증을 통과하지 못한 후보는 담당자 검토 대상으로 남습니다. 시나리오 기준과 맞지 않는 컨베이어·롤러 끼임은 미매칭으로 표시합니다. 법령 검색(8120)이 사업장 등록 기기에서 찾은 위험은 E5를 켜도 첫 초안부터 행으로 둡니다(UX-024, 2026-11-24 팀 결정).

모델을 호출하지 않는 회귀 검사 명령입니다. 저장소 루트에서 실행합니다.

```sh
python -m pytest backend/unit_tests/test_hybrid_authoring.py -q
```

## 사진 기기 탐지 API (2026-12-07)

03 기기 화면이 첨부 사진에서 새 기기 후보를 찾을 때 부른다. 평가표를 만들거나 저장하지 않는다.

- `POST /detect-equipment` (로그인 필요)
- 요청: `{"photos":[{"name":"주방.jpg","place":"주방","data":"data:image/jpeg;base64,..."}]}`. 사진은 1–6장이고 형식은 초안 생성과 같다.
- 응답: `{"enabled":true,"model":"...","names":["튀김기", ...]}`. `names`는 표준 기기 이름만 담고 신뢰도 높은 순으로 정렬한다. 표준 기기에 연결되지 않는 탐지는 뺀다.
- 탐지 서버 미설정(`DETECTOR_UNCONFIGURED`, `AI_UNCONFIGURED`)이면 오류 없이 `{"enabled":false,"names":[]}`를 돌려준다. 그 밖의 실패(`AI_IMAGE_INVALID`, `DETECTOR_FAILED`)는 기존 오류 코드를 유지한다.
- 화면은 등록·추가된 기기를 뺀 결과를 "사진에서 새로 찾은 기기"에 넣는다. 결과는 후보이고 담당자가 확인해 확정한다. `SAFET_PHOTO_ATTACHMENT_ONLY`가 켜져 있으면 이 API를 부르지 않는다.

모의 검사(실제 모델 호출 없음, 저장소 루트에서 실행):

```sh
python -m pytest backend/unit_tests/test_photo_detect.py -q
```


### 검색한 위험카드를 평가표에 추가하기

검색 서비스와 웹 서비스에 같은 [카드별 작업·조치 연결표](../contracts/catalog_risk/search-card-scenarios.json)를 배포한다. 입력 기반 평가표에서 사용자가 검색 후보를 추가하면 해당 카드와 검색 법령, 조치 기준을 함께 저장한다. 법령이 보류된 카드는 법령 칸을 비워 두고, 현장의 현재 조치를 검토한 뒤 위험도를 계산한다. 추가 시나리오는 FOOD-3LEVEL-1.2 검색 후보에만 쓰는 서비스 초안이다. 담당자가 연결을 보류한 카드는 계속 보류한다.

저장소 루트에서 `python -m pytest backend/unit_tests/test_risk_law.py -q`로 카드별 법령 보존, 정책 버전 및 수동 보류 조건을 확인한다.
