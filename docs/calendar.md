# 캘린더 조회와 등록 · F3023

기본 제공자는 **로컬 캘린더**다. 계획을 저장한 뒤 사용자가 캘린더 등록을 확인하면 출발부터 확인한 관람 종료 시각까지를 SQLite에 기록한다. Google Calendar는 개인 PC에서 선택해 연결할 수 있다. 앱의 세션 ID는 이 로컬 설치에서 브라우저 작업 공간을 구분한다.

## 로컬에서 확인

1. 대화에서 직관 계획을 만들고 관람 종료 시각을 입력해 계획을 저장한다.
2. 저장한 계획에서 캘린더 등록을 선택하고 확인한다. 같은 계획을 여러 번 등록하면 기존 이벤트 하나를 유지한다.
3. 캘린더 조회 기간을 선택한다. 조회 결과에는 이 세션에서 등록한 이벤트가 나타난다. 다른 이벤트가 끝나는 순간에 시작하는 일정은 겹침 없이 배치할 수 있다.
4. 계획의 시각을 편집한 후 다시 등록하면 기존 이벤트의 시각을 갱신한다. 캘린더 등록은 사용자가 확인한 시점의 사본이므로 원본 계획을 삭제해도 캘린더에는 등록 당시 일정이 남는다.

## Google Calendar 연결

Google Cloud 프로젝트에서 Google Calendar API를 활성화하고 OAuth 동의 화면을 설정한다. 테스트 상태에서는 사용할 Google 계정을 테스트 사용자로 추가한다. **데스크톱 앱** 유형의 OAuth 클라이언트를 만들고 다운로드한 JSON 파일을 프로젝트 밖에 보관한다. 앱이 요청하는 권한은 `https://www.googleapis.com/auth/calendar.events`이다. 선택한 캘린더에서 일정을 읽고 등록하려면 해당 계정의 쓰기 권한이 필요하다. [Google Python 빠른 시작](https://developers.google.com/workspace/calendar/api/quickstart/python) · [데스크톱 OAuth 흐름](https://developers.google.com/identity/protocols/oauth2/native-app)

서버를 사용할 개인 PC의 **프로젝트 루트**에서 아래 PowerShell 명령을 실행한다. `<세션 UUID>`에는 화면에서 확인한 현재 세션 ID를, JSON 경로에는 다운로드한 실제 파일 경로를 넣는다. OAuth 설치형 앱 연결에는 아래 선택 패키지가 필요하다.

```powershell
.\.venv\Scripts\python.exe -m pip install google-auth-oauthlib tzdata
.\.venv\Scripts\python.exe -m backend.calendar_tools --session-id "<세션 UUID>" --client-config "C:\Users\사용자\Downloads\desktop-client.json"
```

브라우저에서 계정과 권한을 확인하면 로컬 루프백 콜백이 완료된다. CLI는 갱신 토큰과 만료 정보를 Git에서 제외되는 `data/google-calendar/<세션 UUID>.json`에 저장한다. 서버는 필요한 경우 Google 토큰 엔드포인트를 통해 갱신한다. 권한을 철회했거나 갱신이 거절되면 CLI를 다시 실행한다. 공유 PC에서 사용을 끝낼 때는 개인 인증 파일을 삭제하고 Google 계정에서 앱 권한을 철회한다. [Google 데스크톱 앱 승인과 토큰 갱신](https://developers.google.com/identity/protocols/oauth2/native-app)

`backend/.env`에 다음 값을 설정하고 서버를 재시작한다. `GOOGLE_CALENDAR_ID`의 기본값은 `primary`다. 임시 테스트에서는 OAuth로 발급된 단기 액세스 토큰을 `GOOGLE_CALENDAR_ACCESS_TOKEN`에 입력할 수도 있다. 이 방식의 토큰은 만료 후 직접 교체한다. OAuth 파일이 있으면 파일을 우선 사용한다.

```dotenv
CALENDAR_PROVIDER=google
GOOGLE_CALENDAR_SESSION_ID=<클라이언트 연결에 사용한 세션 UUID>
GOOGLE_CALENDAR_ID=primary
GOOGLE_CALENDAR_ACCESS_TOKEN=
```

`CALENDAR_PROVIDER=local`로 설정하고 재시작하면 로컬 캘린더를 사용한다. 두 제공자는 독립적으로 저장한다. 한 설치의 Google 연결은 `GOOGLE_CALENDAR_SESSION_ID`에 지정한 세션에서만 접근할 수 있다. 로컬 연결 상태 화면은 인증 파일 또는 설정의 존재를 보여 주며 실제 권한은 조회·등록 때 확인한다.

## API와 겹침 판정

| 경로 | 입력 | 결과 |
|---|---|---|
| `GET /api/calendar/status` | 쿼리 `session_id` | 제공자, 인증 설정 상태, 안내 |
| `GET /api/calendar/events` | 쿼리 `session_id`, 오프셋 포함 `start`, `end` | 최대 366일 범위에 겹치는 이벤트 배열 |
| `POST /api/calendar/events` | JSON `session_id`, `plan_id`, `confirmed: true` | 확정 등록 이벤트와 신규 생성 여부 |

조회와 등록은 공통 성공·실패 응답을 사용한다. 각 이벤트에는 `id`, `title`, `start`, `end`, 연결된 경우 `plan_id`가 있다. 종료 시각은 포함하지 않는다. 기간을 비교하는 식은 `event.start < query.end && event.end > query.start`이다. Google의 종일 일정은 응답의 캘린더 시간대에서 현지 자정부터 다음 종료 날짜 자정까지로 해석한다. 반복 일정을 개별 날짜로 확장하고 모든 결과 페이지를 읽는다. 취소되었거나 ‘한가함’으로 설정된 일정은 제외한다. [Events.list](https://developers.google.com/workspace/calendar/api/v3/reference/events/list)

등록 입력으로 임의의 제목이나 종료 시각을 받지 않는다. 백엔드가 현재 세션에 저장된 계획의 ID로 구장·시각을 읽는다. Google Calendar에는 세션과 계획으로 유도한 안정된 이벤트 ID, 소유 표식, 계획 ID를 보낸다. 재시도 중 이미 같은 ID가 있을 때는 기존 이벤트의 소유 표식을 확인한다. 변경 사항이 있을 때만 ETag를 조건으로 갱신한다. 원격 API의 오류 원문과 인증 값은 응답에 담지 않는다. [Events.insert](https://developers.google.com/workspace/calendar/api/v3/reference/events/insert) · [비공개 확장 속성](https://developers.google.com/workspace/calendar/api/guides/extended-properties) · [Events.patch](https://developers.google.com/workspace/calendar/api/v3/reference/events/patch)

## 검증

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.verify_calendar
```

실제 FastAPI 라우터와 임시 SQLite로 등록 전 확인, 다른 세션의 계획 접근 차단, 중복·동시 등록, 경계 시각, 기존 등록 갱신을 검증했다. Google 어댑터는 모의 HTTP 응답으로 요청 헤더, 중복 복구, 소유권 불일치, 조건부 갱신, 페이지 순회, 종일 일정, 토큰 갱신, 호출 제한과 타임아웃 처리를 검증했다. 실제 Google 계정의 OAuth 동의·읽기·쓰기 검증은 계정 연결 후 진행할 수 있다.
