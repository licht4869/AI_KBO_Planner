# KBO 직관 일정 플래너

자연어로 응원 구단, 관람 가능한 날짜, 출발지·시각, 경기 시작 전 여유 시간을 입력하면 경기 후보마다 자동차 이동과 도착 마감을 비교한다. 추천 일정에서 경기, 이동 구간, 예상 도착, 구장 예보와 판단 근거를 확인하고 관람 종료 시각을 직접 정해 저장할 수 있다.

**바로가기** · [기능별 실행 화면](#screenshots) · [요구사항 정의서](#requirements) · [Agent 설계 문서](#agent) · [Tool 정의서](#tools) · [API 명세서](#api) · [검증 결과](#verification) · [셀프 체크리스트](#checklist)

## 실행

Windows PowerShell에서 프로젝트 폴더를 연다. Python 3.12.10으로 검증했다. 첫 설치에는 인터넷 연결이 필요하다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

[플래너 열기](http://127.0.0.1:8000/) · [대화형 API 문서](http://127.0.0.1:8000/docs) · [등록 Tool 스키마](http://127.0.0.1:8000/api/tools)

VS Code **Live Server**에서도 모든 화면을 사용할 수 있다. 프로젝트 폴더 전체를 열고 위 FastAPI 서버를 실행한 상태에서 **Go Live**를 누른다. 기본 포트에서는 `http://127.0.0.1:5500/`로 접속한다. Live Server는 `frontend/`를 웹 루트로 제공하고 `/api` 요청은 FastAPI의 8000번 포트로 전달한다. 설정 변경 전에 열어 둔 Live Server는 **Stop Live Server → Go Live**로 한 번 재시작한다.

첫 화면의 **테스트 데이터** 모드에서는 키 없이 예시 질문을 실행할 수 있다. 기준일은 2026-11-19 KST이며 데모 경기 제공 기간은 11월 19~30일이다. 요청 기간이 이 범위를 벗어나면 조회 가능한 구간을 안내한다. 화면에서 **실제 API**를 선택하면 서버 시각과 실연동 어댑터를 사용한다. 데이터베이스는 최초 실행 시 `data/planner.sqlite3`에 생성된다. 로컬 단일 프로세스용 서비스이며 브라우저가 보관한 세션 ID로 대화·목록을 구분한다.

### 키 설정

새 체크아웃에서는 [빈 예시](backend/.env.example)를 `backend/.env`로 복사하고 필요한 값만 입력한다. 테스트 데이터 모드와 로컬 캘린더는 키 없이 실행할 수 있다.

| 변수 | 입력할 값 |
|---|---|
| `KAKAO_REST_API_KEY` | 카카오모빌리티 미래 길찾기와 카카오 로컬 검색에 사용할 REST API 키 |
| `KMA_SERVICE_KEY` | 공공데이터포털 단기예보 조회서비스 일반 인증키(Decoding) |
| `GMS_KEY` | SSAFY GMS 키 |
| `KBO_MODEL`, `GMS_BASE_URL` | 선택 설정. 기본 모델 `gpt-6.1-sol`와 GMS OpenAI 호환 주소를 사용한다. |

| 외부 서비스 | 발급·설정 순서 | 출처와 이용 조건 |
|---|---|---|
| 경기 검색·요청 해석 | SSAFY GMS에서 교육 계정의 키를 발급받아 `GMS_KEY`에 입력한다. 경기 검색은 Responses 웹 검색에서 KBO·한화·네이버 스포츠의 근거 URL을 확인한다. | 교육 계정의 모델·검색 쿼터 적용. [GMS](https://gms.ssafy.io/web/) |
| 장소·미래 길찾기 | 카카오디벨로퍼스에서 앱을 생성하고 카카오맵 사용 권한을 설정한다. 앱의 **REST API 키** 하나를 두 서비스에서 공유한다. | 프로젝트의 2026-11-19 확인값은 키워드 검색 일 100,000건, 미래 길찾기 일 5,000건이다. 실제 앱의 무료 제공량·유료 설정을 확인한다. [로컬 API](https://developers.kakao.com/docs/ko/local/dev-guide) · [운영 정책](https://developers.kakao.com/terms/ko/site-policies) · [길찾기 요금](https://developers.kakaomobility.com/price) |
| 구장 예보 | 공공데이터포털에서 기상청 단기예보 조회서비스 활용 신청 후 승인된 일반 인증키(Decoding)를 입력한다. | 공공누리 제1유형 출처표시. 허용 트래픽은 활용 신청 내역 기준이다. [서비스·이용허락](https://www.data.go.kr/data/15084084/openapi.do) |
| Google Calendar (선택) | Google Cloud에서 Calendar API 활성화 → 데스크톱 OAuth 클라이언트 생성 → 사용자 동의 → 로컬 세션과 연결한다. | 사용자 권한과 프로젝트별 쿼터가 적용된다. 기본 제공자는 SQLite다. [Google 공식 안내](https://developers.google.com/workspace/calendar/api/quickstart/python) · [설정 명령](docs/calendar.md) |

저장 후 서버 터미널에서 **Ctrl+C**를 누르고 위의 Uvicorn 명령을 다시 실행한다. 백엔드 파일 위치를 기준으로 설정을 읽는다. 발급처, 호출 한도, 이용 조건, 필드 매핑과 실연동 검증 상태는 [외부 API 문서](docs/providers.md)에 정리했다.

실제 API 모드에서는 “2025년 10월 29일 한화 홈경기 일정 알려줘”처럼 경기만 검색할 수 있다. 응답에는 한국시간, 홈·원정 구단, 구장, 경기 상태, 검색 출처가 표시된다.

## 시연

| 입력 | 테스트 데이터로 관찰한 결과 |
|---|---|
| 토요일 한화 홈경기, 대전역에서 16시 이후에 차로 출발해서 시작 30분 전까지 도착하게 짜줘. | 11월 21일 LG 원정·한화 홈. 16:00 출발, 16:25 도착, 마감 16:30, 경기 시작 17:00 |
| 11월 21일부터 22일까지 같은 조건으로 계획한 뒤 “기존 계획에서 출발을 30분 늦춰줘. 식사는 경기 전에 가능하면 하고 싶어.” | 토요일은 도착 마감 초과. 1회 재계획해 일요일 16:55 도착을 추천. 지정하지 않은 식사 체류 시간은 안내 후 직행으로 계산 |
| 11월 21일부터 26일까지 대전역에서 23시 출발, 한화 홈경기 30분 전 도착 | 초기 후보와 대안 세 건 모두 미충족. 중단 사유와 조정할 조건을 안내 |
| 11월 23일 한화 홈경기 대전역에서 14시 출발 경기 시작 30분 전 도착 | 예보 누락 사유와 함께 14:25 도착 예정인 경로 제공 |
| 이 서비스는 어떻게 사용해? | 외부 Tool 호출 0회 |

임시 DB에서 대표 요청, 후속 대화, 이벤트 순서, 동시 저장, 충돌 경계, 수정·삭제, 로거 분리, 다른 세션 접근, 별도 프로세스의 재조회까지 다시 검증할 수 있다.

```powershell
.\.venv\Scripts\python.exe -m tests.verify
.\.venv\Scripts\python.exe -m tests.verify_providers
.\.venv\Scripts\python.exe -m tests.verify_checklist
```

[입력·기대·실제 응답·호출 순서·소요 시간](docs/evidence/scenarios.json) · [정상 요청 전체 로그](docs/evidence/normal-log.json) · [재계획 전체 로그](docs/evidence/replan-log.json)

별도 어댑터 시험 5건은 HTTP 응답을 모의해 웹 검색 결과의 출처·KST 날짜·구단 검증, 경로 이동 시간 누락, 빈 장소·쿼터 초과, 예보 자료·범위, GMS Tool 호출 스키마를 검사한다.

<a id="screenshots"></a>

## 기능별 실행 화면

토요일 한화 홈경기를 요청한 결과다. 대전역에서 16:00에 출발하면 16:25 도착 예정이고, 16:30 마감까지 5분이 남는다.

![직관 추천 결과에 표시된 경기, 출발·도착·마감 시각과 일정 저장 버튼](docs/screenshots/03-conversation.png)

아래에서 기능명을 펼치면 실행 화면을 볼 수 있다. 2026-11-20에 임시 SQLite와 Chromium으로 촬영했다. 경기·경로·예보는 테스트 데이터이며 캘린더는 로컬 제공자를 사용했다. 키 누락과 모델 판단 화면의 검증 조건은 각 사진에 표시했다.

<details>
<summary>첫 화면과 모바일 메뉴</summary>

**응원 구단과 데이터 모드를 선택하고 예시 질문으로 대화를 시작한다.**

![응원 구단과 데이터 모드를 선택하고 예시 질문으로 대화를 시작한다.](docs/screenshots/01-home.png)

**모바일에서는 메뉴 버튼으로 관람 조건과 다른 화면을 연다.**

![모바일에서는 메뉴 버튼으로 관람 조건과 다른 화면을 연다.](docs/screenshots/02-mobile.png)

</details>

<details>
<summary>경기 검색과 후속 대화</summary>

**11월 29일~12월 2일을 검색하면 경기 목록 아래에 데모로 확인한 기간(11월 29~30일)이 나온다.**

![11월 29일~12월 2일을 검색하면 경기 목록 아래에 데모로 확인한 기간(11월 29~30일)이 나온다.](docs/screenshots/16-schedule-range.png)

**구단만 입력하면 빠진 날짜·출발 장소·시각·도착 여유를 되묻는다.**

![구단만 입력하면 빠진 날짜·출발 장소·시각·도착 여유를 되묻는다.](docs/screenshots/21-clarify.png)

**주말 계획에서 출발만 30분 늦추자 일요일 16:55 도착으로 추천이 바뀌었다.**

![주말 계획에서 출발만 30분 늦추자 일요일 16:55 도착으로 추천이 바뀌었다.](docs/screenshots/22-follow-up.png)

**사용법 질문에는 경기 조회 없이 예시 입력을 안내한다.**

![사용법 질문에는 경기 조회 없이 예시 입력을 안내한다.](docs/screenshots/25-help.png)

</details>

<details>
<summary>식당 경유와 구장 날씨</summary>

**이동 경로를 펼치면 식당을 거치는 두 구간의 출발·도착 시각과 거리를 확인할 수 있다.**

![이동 경로를 펼치면 식당을 거치는 두 구간의 출발·도착 시각과 거리를 확인할 수 있다.](docs/screenshots/17-meal-route.png)

**구장 예보에서 발표 시각, 대상 시각, 강수 확률과 기온을 확인한다.**

![구장 예보에서 발표 시각, 대상 시각, 강수 확률과 기온을 확인한다.](docs/screenshots/20-forecast.png)

</details>

<details>
<summary>일정 저장·상세·수정·삭제</summary>

**추천을 저장할 때 실제 관람 종료 예정 시각을 입력한다.**

![추천을 저장할 때 실제 관람 종료 예정 시각을 입력한다.](docs/screenshots/23-save.png)

**저장한 일정의 상세를 열어 경기와 이동 계획을 다시 확인한다.**

![저장한 일정의 상세를 열어 경기와 이동 계획을 다시 확인한다.](docs/screenshots/04-plans.png)

**수정 창에서 구장과 출발·경기 시작·종료 시각을 변경할 수 있다.**

![수정 창에서 구장과 출발·경기 시작·종료 시각을 변경할 수 있다.](docs/screenshots/18-edit.png)

**삭제할 일정을 확인한 뒤 목록에서 제거한다.**

![삭제할 일정을 확인한 뒤 목록에서 제거한다.](docs/screenshots/19-delete.png)

</details>

<details>
<summary>캘린더 등록과 조회</summary>

**저장한 계획에서 로컬 캘린더 등록 내용을 확인한다.**

![저장한 계획에서 로컬 캘린더 등록 내용을 확인한다.](docs/screenshots/24-register.png)

**등록 후 캘린더에서 날짜 범위를 조회하면 해당 일정이 표시된다.**

![등록 후 캘린더에서 날짜 범위를 조회하면 해당 일정이 표시된다.](docs/screenshots/07-calendar.png)

</details>

<details>
<summary>실행 로그·재계획·Agent 판단</summary>

**실행 로그에서 요청별 타임라인을 열어 단계와 Tool 호출 순서를 확인한다.**

![실행 로그에서 요청별 타임라인을 열어 단계와 Tool 호출 순서를 확인한다.](docs/screenshots/05-timeline.png)

**도착 마감을 맞출 수 없는 요청에서 다음 후보로 넘어가는 재계획 지점을 확인한다.**

![도착 마감을 맞출 수 없는 요청에서 다음 후보로 넘어가는 재계획 지점을 확인한다.](docs/screenshots/15-replan.png)

**Planner가 넘긴 작업과 Worker의 수행 결과를 순서대로 볼 수 있다.**

![Planner가 넘긴 작업과 Worker의 수행 결과를 순서대로 볼 수 있다.](docs/screenshots/08-worker.png)

**로그 평가에서 경고와 근거 이벤트의 순번을 확인한다.**

![로그 평가에서 경고와 근거 이벤트의 순번을 확인한다.](docs/screenshots/09-audit.png)

**GMS 응답을 모의한 도움말 요청이다. 이벤트 상세에 선택한 의도(help)가, 본문에 분류 근거가 표시된다.**

![GMS 응답을 모의한 도움말 요청이다. 이벤트 상세에 선택한 의도(help)가, 본문에 분류 근거가 표시된다.](docs/screenshots/26-model-intent.png)

</details>

<details>
<summary>규정·선수 지식 검색</summary>

**인필드 플라이 질문의 검색 결과에서 근거 문서의 출처와 인용 본문을 펼쳤다.**

![인필드 플라이 질문의 검색 결과에서 근거 문서의 출처와 인용 본문을 펼쳤다.](docs/screenshots/10-rag.png)

</details>

<details>
<summary>처리 중·부분 실패·키 누락</summary>

**응답을 기다리는 동안 처리 중 상태를 표시한다.**

![응답을 기다리는 동안 처리 중 상태를 표시한다.](docs/screenshots/11-processing.png)

**11월 23일 데모 예보가 누락되어도 이동 계획은 제공된다.**

![11월 23일 데모 예보가 누락되어도 이동 계획은 제공된다.](docs/screenshots/12-partial-forecast.png)

**별도 서버에서 키를 비우고 실제 API 모드로 요청해 GMS_KEY 설정 안내를 확인했다.**

![별도 서버에서 키를 비우고 실제 API 모드로 요청해 GMS_KEY 설정 안내를 확인했다.](docs/screenshots/13-key-missing.png)

</details>

<details>
<summary>API 명세와 등록 Tool</summary>

**FastAPI의 /docs에서 대화·계획·로그·캘린더 API를 확인한다.**

![FastAPI의 /docs에서 대화·계획·로그·캘린더 API를 확인한다.](docs/screenshots/06-openapi.png)

**/api/tools는 등록된 외부·로컬 Tool의 입력과 출력 스키마를 JSON으로 제공한다.**

![/api/tools는 등록된 외부·로컬 Tool의 입력과 출력 스키마를 JSON으로 제공한다.](docs/screenshots/14-tool-registry.png)

</details>

<a id="agent"></a>

## Agent 설계 문서

1. **요청 분석** — 인사·사용법은 즉시 응답한다. 관람 요청은 날짜, 구단, 홈·원정, 출발 위치·시각, 마감 여유와 식사 조건을 추출한다. 필수 조건이나 장소 선택이 필요하면 되묻는다. 경기 목록만 요청하면 기준일부터 7일을 조회한다. 이동 계획을 요청하면 관람일 등 빠진 필수 조건을 되묻는다.
2. **계획과 실행** — LangGraph 상태에 조건, Tool 순서·입력 출처, 후보, 진행 위치, 호출 결과를 둔다. 경기 ID와 구장 좌표를 경로 조회에 넘긴다. 식당을 경유하면 첫 이동의 예상 도착에 식사 시간을 더해 두 번째 이동을 조회한다. 구장 ID와 경기 시각은 예보 입력이다.
3. **판단** — 도착 마감은 경기 시작에서 도착 여유를 뺀 시각이다. 출발 시각에 이동·체류·합의한 여유를 더한 예상 도착이 마감과 같거나 빠르면 충족이다. 초 단위로 비교한다. 필수 값 누락은 판단 보류, 예보 단독 실패는 보조 정보 누락으로 표시한다.
4. **재계획과 응답** — 허용한 조건에서 다음 후보를 최대 3회 평가한다. 이전과 같은 Tool·입력은 캐시하고 새 출발 시각에는 새 경로를 조회한다. 평가 내역, 미리보기, 보조 자료, 출처, 안내 문구를 응답에 보낸다. 세션·모드별 SQLite 맥락에는 직전 요청과 답변, 조건, 선택 후보와 미리보기, 재사용 가능한 결과가 남는다.
5. **이벤트** — Agent는 발행 함수에 단계·도구·선택 사유·결과를 전달한다. 서버가 세션·요청 ID, 순서, 시각을 붙인다. 화면은 요청별 이벤트를 폴링한다. 별도 SQLite 구독자는 LLM 없이 기록한다. 서버 시작 전에 `PLANNER_LOGGING=0`을 설정하면 구독자를 분리할 수 있다.
6. **저장** — 세션의 검증된 미리보기와 사용자가 입력한 종료 시각을 사용한다. 세션·요청 유일 키와 SQLite 쓰기 트랜잭션으로 중복 저장을 처리한다. 두 일정의 시작이 각각 상대 일정의 종료보다 이를 때 충돌한다. 수정으로 이동 계산이 무효화되면 기존 경로·예보를 비우고 재조회 필요 상태를 표시한다.

| LangGraph 노드 | 입력 | 출력·다음 단계 |
|---|---|---|
| `analyse` | 발화, 기준일, 세션 맥락, 화면 조건 | 조건 변경분·의도. 사용법·추가 질문은 바로 `respond` |
| `plan` | 확정 조건, 조회 유형 | 필요한 도구와 각 입력의 출처를 담은 작업 목록 |
| `discover → review_discovery` | 작업 목록과 날짜·구단·장소 또는 지식 질문 | 후보 ID·장소·문서 또는 즉시 응답. 기록된 실행을 검토하고 경고 시 `repair` |
| `evaluate → review_candidate` | 후보·출발안·경로·예보·선택한 캘린더 | 마감 대비 여유(초), 후보별 판정·제외 사유, 충족 시 미리보기 |
| `replan / repair` | 미충족 결과·남은 대안 또는 로거의 경고 | 다음 후보·출발안 또는 재구성한 작업 목록. 후보 평가 또는 경고 발생 단계로 복귀 |
| `finish / respond` | 후보 소진·상한 또는 이미 정해진 결과 | 종료 사유·추가 질문·추천을 반환. 요청 종료 시 감사 판정과 맥락을 저장 |

실제 API 모드에서 Planner는 규칙으로 분류하기 어려운 발화만 GMS로 해석한다. 모델이 의도를 분류하면 로그의 decision 이벤트에 선택값(output.intent)과 사용자의 요청에서 파악한 근거(reason)를 기록한다. 경기 웹 검색은 별도의 외부 Tool 호출이다. Worker는 허용된 식당 검색어 대안이 있고 첫 실패가 `NO_RESULT`, `NOT_FOUND`, `INVALID_INPUT`일 때 모델에 재시도·생략·재계획을 묻는다. 로깅 Agent는 원본 이벤트를 그대로 저장하고, 규칙 판정이 이상인 실연동 요청에서만 모델에 원인 진단을 요청한다. 모델을 사용하지 않는 정상 경로와 구조 변경 전후 수치는 아래 심화 기능 비교표에서 확인할 수 있다.

Planner의 `planner_task`에는 `tool, arguments, fixed, alternatives`가, Worker의 `worker_result`에는 `tool, action, attempts, error_code`가 들어간다. 저장된 이벤트가 일부 누락되면 감사 결과를 판정 보류로 둔다. 같은 세션·모드에서 성공한 Tool 결과는 최대 80건을 유지하고, 실연동에서는 300초 이내만 재사용한다. 캘린더는 매번 조회한다. [그래프와 메모리](backend/agent.py) · [작업 정의](backend/planner.py) · [실행·캐시](backend/worker.py) · [이벤트](backend/events.py)

<a id="tools"></a>

## Tool 정의서

외부 조회와 RAG·캘린더의 성공 결과에는 `ok, data, source, fetched_at`이 있고, 실패 결과에는 `ok=false`와 `error.{code,message,retryable}`이 있다. 아래 표의 출력은 성공 시 `data` 기준이다. 저장 계획 목록은 HTTP 배열을 직접 반환한다. 좌표는 경도·위도 순서이고 이동 시간은 초, 거리는 미터다. [등록된 전체 JSON 스키마](http://127.0.0.1:8000/api/tools)

| 유형 · 이름 | 용도와 입력 | 출력 · 실패 처리 |
|---|---|---|
| 외부 `find_kbo_games` | 구단 `team`, 선택 `start_date, end_date, home_only`(기본 true) | `games[]`의 경기 ID·홈/원정·시각·상태·구장·근거 URL, 요청 기간(start_date/end_date), 실제 조회 기간(queried_start_date/queried_end_date), 범위 차이 안내(coverage_notice). 빈 일정은 `NO_RESULT`, 근거 부족은 `SEARCH_UNVERIFIED` |
| 외부 `search_places` | 출발지·식당 `query`, 선택 `near, category, radius`(기본 1,000m) | `places[]`의 ID·이름·좌표·주소·URL. 빈 결과는 `NO_RESULT`, 여러 장소는 사용자 선택 |
| 외부 `estimate_drive` | `game_id, origin, destination, departure` | `game_id, seconds, meters, departure, url`. 경로 없음 또는 이동 시간 누락이면 도착 판단 보류 |
| 외부 `get_stadium_forecast` | `stadium_id, at` | 구장·주소·발표/예보 시각·강수·기온·URL. 범위 밖은 `FORECAST_UNAVAILABLE`, 해당 행 누락은 `NO_RESULT`. 이동 결과는 제공 |
| 로컬 `search_kbo_knowledge` | 규정·선수 질문 `query`, 선택 `top_k`(기본 3, 최대 5) | `retriever, matches[]`에 문서 ID·제목·인용·출처·쪽·기준일·점수. 색인 없음은 `NO_INDEX`, 근거 없음은 `NO_RESULT` |
| 로컬 `list_calendar_events` | `session_id, start, end` | `provider, events[]`. 최대 366일. 기간 오류나 Google 미연결을 구분 |
| 로컬 `register_calendar_event` | 저장 계획 `plan_id`, 소유 세션 `session_id`, 명시 동의 `confirmed` | `provider, event, created`. 제목·시각은 저장소에서 읽는다. 미동의·타 세션 계획은 각각 `CONFIRMATION_REQUIRED`, `PLAN_NOT_FOUND` |
| 로컬 `list_saved_plans` | `session_id`로 계획 목록 조회 | `Plan[]`, 빈 목록은 `[]`. 세션 누락·형식 오류는 HTTP 422 |

**등록·확장 방법.** 외부 조회는 Pydantic 입력·출력 모델과 데모/실연동 실행 함수를 만든 뒤 `backend/tools.py`의 `TOOLS`에 이름, 설명, 모델 두 개, 함수, 제공자를 등록한다. `registry()`와 모델에 넘기는 외부 Tool 목록이 이를 읽는다. 자동 계획에 사용할 때는 `backend/planner.py`에서 선택 조건과 입력 출처를 정하고 Agent에서 앞 단계 결과를 연결한다. 로컬 기능은 해당 모듈과 REST 라우터 또는 내부 호출 경로를 구현한 뒤 `registry()`에 스키마를 공개한다. 등록 후 `/api/tools`와 정상·입력 오류·공급자 실패 응답을 대조한다.

<a id="api"></a>

## API 명세서

POST·PATCH 본문은 JSON, ID는 UUID다. 캘린더 범위와 일정 쓰기에는 UTC 오프셋을 포함한 ISO 8601 시각을 사용한다. 대화의 최소 요청 예시는 `{"message":"이 서비스는 어떻게 사용해?"}`다. 후속 대화는 응답의 `session_id`를 재사용하고 새 발화에는 새 `request_id`를 쓴다. [대화형 명세](http://127.0.0.1:8000/docs) · [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)

| 메서드 · 경로 | 입력 | 성공 응답 |
|---|---|---|
| POST `/api/chat` | 본문 `message`(1~3000자), 선택 `session_id, request_id, mode, conditions` | `session_id, request_id, status, answer, preview, events[]`, 평가·문서·작업 등. 모드 기본값은 `demo` |
| GET `/api/events/{session_id}/{request_id}` | 경로의 두 ID | 현재·최근 요청의 `Event[]`. 이벤트에 순번·시각·종류·단계 포함 |
| POST `/api/plans` | 본문 `session_id, request_id, end` | `Plan`에 ID·경기·구장·시각·생성일·겹치는 ID 배열 `conflicts` 포함 |
| GET `/api/plans` · GET `/api/plans/{plan_id}` | 쿼리 `session_id` | 목록 `Plan[]` · 상세 `Plan` |
| PATCH · DELETE `/api/plans/{plan_id}` | 쿼리 `session_id`. 수정 본문은 `stadium, start, game_start, end` 중 변경 필드 | 수정한 `Plan` · 삭제 후 204 |
| GET `/api/logs` | 쿼리 `session_id` | `[{session_id, updated_at, event_count}]` |
| GET · DELETE `/api/logs/{session_id}` | 경로의 세션 ID | 순서대로 저장한 `Event[]` · 삭제 후 204 |
| GET `/api/calendar/status` | 쿼리 `session_id` | `{provider, connected, message}` |
| GET `/api/calendar/events` | 쿼리 `session_id, start, end` | 캘린더 Tool 응답, `data.events[]` |
| POST `/api/calendar/events` | 본문 `session_id, plan_id, confirmed` | 캘린더 Tool 응답, `data.event, data.created, data.provider` |
| GET `/api/tools` | 없음 | 외부·로컬 Tool 정의 배열 |

HTTP 422는 잘못된 입력·시각 순서, 404는 해당 세션에서 찾을 수 없는 계획, 409는 저장할 현재 미리보기가 없는 경우다. 캘린더의 미동의·연결 실패 등 업무 오류는 응답 본문의 `ok`와 `error.code`로 확인한다.

## 심화 기능 사용과 검증

- **로그 평가(F3020)** — 대화 결과와 실행 로그에서 규칙 판정, 경고의 이벤트 순번, 별도 원인 진단을 확인한다. SQLite에 기록된 작업 목록과 실제 호출을 비교해 동일 도구·입력 재호출, 계획 밖 호출, 재계획 3회 초과를 구분한다. 증거가 부족하면 판정을 보류한다. 실연동의 이상 실행에서만 로깅 Agent가 GMS에 진단을 요청한다. [브라우저 로그 평가](docs/screenshots/09-audit.png)
- **Planner와 Worker(F3021)** — Planner가 도구, 입력, 고정 필드, 변경 가능한 검색어를 정한다. Worker가 실행 결과와 처리 방향을 돌려주고, Planner는 실패 사유 또는 로깅 Agent의 경고를 받아 다음 작업 목록을 구성한다. Worker는 실연동에서 변경 가능한 식당 검색어가 실패한 경우에만 GMS를 사용할 수 있다. 같은 도구의 허용 검색어로 최대 1회 재시도한다. 필수 정보 누락·인증 오류는 즉시 안내한다. `WORKER_LLM=0`으로 Worker의 모델 판단만 끌 수 있다. [작업 전달 화면](docs/screenshots/08-worker.png)
- **지식 검색(F3022)** — “인필드 플라이 규칙 알려줘” 또는 “류현진 선수 프로필 알려줘”라고 입력한다. 답변에서 2회차 자료의 제목·본문과 원출처를 확인할 수 있다. 자료는 2026-10-21 스냅샷이다. 기존 DB 파일이 없어 원본 자료를 재색인했다. 1,082개 항목의 오프라인 색인을 포함하며 이 작업 환경에서는 공개 규정 4개 문서로 Chroma도 재구축했다. [색인 구성과 재현](docs/rag.md) · [실제 GMS 임베딩 검색 결과](docs/evidence/rag-live.json) · [검색 화면](docs/screenshots/10-rag.png)
- **캘린더(F3023)** — 기본값은 로컬이다. 저장한 일정에서 등록 내용을 확인하면 캘린더에 추가된다. 관람 조건에서 캘린더 확인을 켜면 출발부터 경기 시작 시점까지 겹치는 후보를 제외한다. 관람 종료는 저장 시 입력하므로 이 단계의 충돌 판단은 경기 시작 시점까지 적용한다. 캘린더 화면에서는 세션과 기간으로 일정을 조회한다. Google로 전환할 때에는 개인 PC에서 OAuth를 연결한다. [캘린더 사용·연결 절차](docs/calendar.md) · [등록 화면](docs/screenshots/07-calendar.png)

### 구조 변경 전후 비교

기존 흐름은 메인 Agent가 Tool을 직접 호출했다. 현재는 Planner가 작업을 전달하고 Worker가 실행한 뒤 로깅 Agent가 기록을 검증한다. 아래 수치는 같은 대표 입력을 임시 SQLite와 테스트 데이터로 실행한 단일 측정값이다.

| 입력 | 기존 재계획 / 처리 시간 | 심화 적용 후 재계획 / 처리 시간 | 결과 |
|---|---:|---:|---|
| 토요일 16시 대전역 출발 | 0회 / 98.3ms | 0회 / 137.8ms | 16:25 도착 |
| 허용한 주말 일정에서 출발 30분 지연 | 1회 / 124.7ms | 1회 / 189.8ms | 일요일 경기 선택 |
| 23시 출발, 후보 모두 마감 초과 | 3회 / 238.0ms | 3회 / 394.7ms | 상한에서 중단 |

식사가 필수인 시나리오에서는 첫 검색어의 빈 결과와 GMS 판단 응답을 모의했다. Worker LLM을 끄면 모델 호출 0회·재계획 0회·133.5ms로 종료했다. 켜면 모델 호출 1회·재계획 0회·221.5ms로 다른 허용 검색어에서 식당을 찾아 계획을 완성했다. 별도 실연동에서 GMS의 재시도 선택과 이상 로그 원인 진단, 대화 API의 Chroma 근거 3건 반환을 확인했다. Google Calendar는 모의 HTTP로 등록·조회·갱신·오류를 검증했다. 개인 Google 계정에는 연결하지 않았다.

```powershell
.\.venv\Scripts\python.exe -m tests.verify_advanced
.\.venv\Scripts\python.exe -m tests.verify_rag
.\.venv\Scripts\python.exe -m tests.verify_calendar
```

<a id="requirements"></a>

## 요구사항 정의서

필수 범위는 외부 조회(F3001~F3004), 관람 제약 판단·재계획·맥락(F3005~F3011), 실행 로그(F3012~F3014), 계획 관리(F3015~F3016), API와 화면(F3017~F3019)이다. 심화 범위로 로그 평가·역할 분담·지식 검색·캘린더(F3020~F3023)를 선택했다.

**도메인과 기획 검증.** “토요일 한화 홈경기에 대전역에서 16시 이후 출발해 시작 30분 전 도착”은 경기 시작, 출발지 좌표, 미래 이동 시간을 조합해야 판단할 수 있다. 저장 결과물은 사용자가 종료 시각을 확정한 관람 계획이다. 실연동 기록에서 장소 5건, 경로 3,881m·892초, 구장 기온 4°C를 확인했다. 이동 시간 누락을 주입한 시험에서는 거리만 유지하고 판정을 보류한다. 경기 검색은 출처가 부족한 응답도 있어 검색 도메인·실제 인용 URL·KST 날짜를 대조한 경기만 채택하도록 설계했다. 예보의 강수 필드도 의미가 확인된 값만 표시한다. [기획 시험과 필드 대조](docs/providers.md) · [어댑터 검증](tests/verify_providers.py)

| 번호 | 구현 위치 | 확인 항목 |
|---|---|---|
| F3001 | backend/tools.py | 등록명·설명·입출력·실패 스키마와 외부·로컬 유형 |
| F3002 | tools.find_games | GMS 웹 검색·검색 출처·KST 날짜·구단 필터, 기본 7일 |
| F3003 | tools.drive | 경기 ID, 출발 시각별 이동 초·미터 |
| F3004 | tools.search, tools.forecast | 장소명·주소·링크·빈 결과, 구장 격자·경기 시각의 보조 예보 |
| F3005 | backend/agent.py | 날짜·구단·출발·도착·식사 조건과 추가 질문 |
| F3006 | planner.plan, agent.analyse | 작업 순서와 입력 출처, 사용법 요청 분기 |
| F3007 | agent.discover/evaluate | 후보·좌표 연결, 부분 실패 처리 |
| F3008 | agent.evaluate | 제한 시간, 충족·미충족·보류 |
| F3009 | agent.replan | 3회 상한과 입력별 캐시 |
| F3010 | agent.run_chat, SQLite sessions 테이블 | 세션·모드 격리와 필드 단위 갱신 |
| F3011 | agent.evaluate/finish, frontend/app.js | 일정·경로·판단·보조 자료와 제외 사유 |
| F3012 | backend/events.py | 요청별 순번, Tool·단계·재계획 기록 |
| F3013 | events.log_event | 독립 SQLite 구독자, 분리 실행 |
| F3014 | backend/main.py, 실행 로그 화면 | 세션별 조회·삭제 |
| F3015 | main.save/plans/detail | 저장·조회, 중복 방지·시간 충돌 안내 |
| F3016 | main.edit/remove | 날짜·시각·구장 변경, 계산 무효화·삭제 |
| F3017 | backend/main.py | FastAPI·Pydantic·로컬 Swagger UI |
| F3018 | frontend/ | HTML/CSS/JS, 대화·저장 일정·실행 로그 |
| F3019 | frontend/app.js, EventBus | 처리 상태, 폴링, 실패·재계획 표시 |
| F3020 | backend/supervision.py, events.EventBus.recorded | 세 가지 이상 징후, 근거 부족, 진단 실패 보존 |
| F3021 | backend/planner.py, worker.py, agent.py | 고정 인자, 조건부 재시도, 경고에 따른 작업 목록 재구성 |
| F3022 | backend/rag.py, scripts/build_rag_index.py | 2회차 벡터 검색, 원출처, NO_INDEX |
| F3023 | backend/calendar_tools.py, calendar_api.py | 세션별 조회·확인 등록, 충돌 재계획, Google 어댑터 |
| NF3001 | backend/.env, .gitignore | 환경변수 키 관리, 빈 설정 예시 |
| NF3002 | tools.request, events.sanitize, main.invalid_input | 제공자·입력 오류 정제와 설정 키 값 마스킹 |
| NF3003 | tools.call_tool, agent.evaluate | 예보 실패 시에도 경로 전달 |
| NF3004 | agent.after_evaluate | 초기 1회 + 재계획 3회 |
| NF3005 | docs/evidence/scenarios.json, worker.execute | 전체 요청 시간 실측, 같은 세션의 유효한 검색 결과 재사용 |
| NF3006 | frontend/, backend/ | 화면, Agent, Tool, 이벤트, 저장소 분리 |
| NF3007 | docs/providers.md | 공식 출처·계정 한도·이용 조건 |

### 비기능 요구사항 검증 결과 (2026-11-19)

- **NF3001·NF3002** — 현재 사용 중인 키 3개의 원문 및 URL 인코딩 값을 소스·설정 예시·제출 자료에서 검색해 일치 0건을 확인했다. 실제 비밀 설정 파일과 런타임 DB는 제출 대상에서 제외한다. 계획 수정과 이벤트에 가상 키를 넣어 저장 응답·중첩 데이터의 마스킹을 검사했다. FastAPI는 `frontend/`만 사이트 파일로 제공한다. VS Code Live Server로 화면을 미리 볼 때도 같은 폴더를 루트로 사용하도록 설정했다. 기존 Live Server는 재시작 후 적용된다.
- **NF3003·NF3004** — 예보 어댑터에 내부 예외를 발생시켜도 이동 계획이 반환됐고 예외 원문은 응답에서 발견되지 않았다. 미충족 시나리오는 최초 평가와 재계획 3회 후 종료됐다. 호출 한도를 초과한 예보 Tool은 같은 요청 안의 나머지 후보에서 추가 호출 0회였다.
- **NF3005** — 임시 SQLite DB를 사용하는 FastAPI에서 전체 요청을 측정했다. 구조 변경 전 측정은 9.6~238.0ms였고, 링크한 심화 구조의 시나리오 기록 10건은 10.7~394.7ms였다. 실제 GMS에 “2025년 10월 29일 한화 홈경기 일정 알려줘”를 보낸 결과, 같은 세션의 첫 요청은 15.25초, 반복 요청은 2.73초였다. 두 응답 모두 경기 1건을 반환했고 반복 요청에서 경기 검색 Tool 결과 재사용을 확인했다. PDF에는 초 단위 합격선이 없으며 이 수치는 단일 사용자 표본이다. [시나리오별 측정값](docs/evidence/scenarios.json)
- **NF3006·NF3007** — 화면은 Fetch로 FastAPI를 호출하며 Agent·Tool·이벤트·SQLite는 별도 모듈이다. 공급자별 인증, 출처 링크, 쿼터, 이용 조건과 실제 호출 결과를 문서에 기록했다. 개인 계정의 잔여 쿼터와 계약별 추가 조건은 계정 화면에서 확인해야 한다. [외부 API와 데이터 출처](docs/providers.md)

## 참조 범위와 제출 상태

- [3회차 요구사항 정의서](AI코어프로젝트_3회차_요구사항정의서.pdf)의 필수·심화·비기능 요구사항과 4장 검증 기준을 사용했다. 기본 의존성은 [requirements.txt](requirements.txt)에 고정했다. 선택 패키지와 설정은 지식 검색·캘린더 문서에 정리했다.
- 구현 소스는 [FastAPI·Agent·Tool](backend/), [프론트엔드](frontend/), [색인 빌드](scripts/build_rag_index.py), [검증 코드](tests/)에 있다. 아래 셀프 점검에는 프로젝트에 포함된 엑셀 양식을 사용했다.
- GMS 대화·경기 검색과 카카오·기상청 실연동 결과를 [검증 기록](docs/providers.md)에 정리했다. 과제의 1일차 기획 검증 통과 여부는 별도 확인이 필요하다.

<a id="verification"></a>

## 검증 결과

2026-11-20에 임시 SQLite로 대표 요청 10건을 다시 실행했다. 테스트 데이터, 키 누락, 모의 공급자, 과거 실연동을 구별해 기록했다. 아래 시간은 이번 단일 실행의 전체 대화 API 응답 시간이다. [10건의 요청·기대·실제 답변·순번별 실행 이력](docs/evidence/scenario-traces.json)

| 대표 요청 | 기대와 실제 결과 | 재계획 | 처리 시간 |
|---|---|---:|---:|
| 토요일 한화 홈경기, 대전역 16시 출발, 경기 30분 전 도착 | 예상대로 16:25 도착. 마감까지 5분 | 0 | 138.4ms |
| 토·일 중 같은 조건에서 출발을 30분 늦추고 식사는 가능하면 | 토요일 제외, 일요일 16:55 도착. 지정하지 않은 식사 시간은 안내 후 직행 | 1 | 215.4ms |
| 11월 21~26일, 대전역 23시 출발 | 후보 4건 모두 미충족. 상한에서 종료하고 조정할 조건을 안내 | 3 | 362.6ms |
| 11월 23일 경기, 대전역 14시 출발 | 예보 누락 사유와 14:25 도착 계획을 함께 반환 | 0 | 129.0ms |
| “이 서비스는 어떻게 사용해?” | 사용법 반환, 외부 Tool 호출 0회 | 0 | 39.0ms |

### PDF 4장 항목별 증빙

| 검증 범위 | 확인 결과와 증빙 |
|---|---|
| 4.1 Tool | 등록 8개, 외부 Tool 4개의 정상 필드·잘못된 입력·키 누락을 대조했다. 데모 제공 기간과 요청 기간이 다를 때 조회 가능 구간을 확인했다. [등록 화면](docs/screenshots/14-tool-registry.png) · [응답 필드·오류 코드](docs/evidence/checklist.json) |
| 4.2 메인 Agent | 조건 추출, 추가 질문, Tool 없는 분기, 후보 계산, 캐시, 재계획과 상한을 확인했다. [추천 화면](docs/screenshots/03-conversation.png) · [실제 그래프 노드](docs/evidence/checklist.json) · [재계획 화면](docs/screenshots/15-replan.png) |
| 4.3 로깅 | 원본과 저장 이벤트 일치, 구독자 분리, 저장 예외 후 정상 응답, 세션 조회·삭제를 확인했다. 모델 분류 이벤트의 선택 의도와 근거를 세션 로그에서 재조회했다. [타임라인](docs/screenshots/05-timeline.png) · [로거 장애·판단 이벤트](docs/evidence/checklist.json) |
| 4.4 계획 | 중복 저장, 시간 겹침 안내, 수정·삭제 및 다른 프로세스에서 다시 읽기를 확인했다. [계획 상세 화면](docs/screenshots/04-plans.png) · [API 검증](tests/verify.py) |
| 4.5 서비스·화면 | 대화·계획·로그 API 및 브라우저의 요청 중·부분 실패·키 누락 상태를 확인했다. [API 문서 화면](docs/screenshots/06-openapi.png) · [처리 중](docs/screenshots/11-processing.png) · [예보 실패](docs/screenshots/12-partial-forecast.png) · [키 누락](docs/screenshots/13-key-missing.png) |
| 4.6 심화 | 감사 경고와 작업 재구성, Worker 조건부 재시도, RAG 출처·색인 누락, 로컬 일정 충돌을 확인했다. Google 등록·조회는 모의 HTTP로 검증했다. [감사](docs/screenshots/09-audit.png) · [Worker](docs/screenshots/08-worker.png) · [RAG](docs/screenshots/10-rag.png) · [캘린더](docs/screenshots/07-calendar.png) |
| 4.7 대표 시나리오 | 필수 유형 5개를 포함한 10건에서 기대 상태와 재계획 횟수가 일치했다. [정상 요청 전체 로그](docs/evidence/normal-log.json) · [재계획 전체 로그](docs/evidence/replan-log.json) · [요청별 추적 기록](docs/evidence/scenario-traces.json) |
| 4.8 비기능 | 위 NF3001~NF3007 표와 측정 기록에 공개 설정·마스킹·오류 격리·재계획 상한·시간·구조·출처를 대조했다. [예외 처리 검증](tests/verify.py) · [공급자별 자료](docs/providers.md) |
| 4.9 제출 전 점검 | 문서·소스·화면·로그와 작성한 엑셀을 대조했다. 전체 필수 기능 통과 여부는 아래 27번에 기록했다. [작성한 셀프 체크리스트](셀프체크리스트.xlsx) |

같은 날 공급자 어댑터 시험 5건, RAG 시험 6건, 심화 역할·감사·캘린더 제약 시험, 로컬 및 모의 Google 계약 시험이 통과했다. 식당 검색 실패를 모의한 비교에서 Worker 판단을 끄면 144.0ms·모델 0회·계획 생성 불가, 켜면 205.0ms·모델 1회·계획 생성 성공이었다. 두 실행 모두 재계획은 0회였다. [공급자](tests/verify_providers.py) · [RAG](tests/verify_rag.py) · [심화](tests/verify_advanced.py) · [캘린더](tests/verify_calendar.py)

<a id="checklist"></a>

## 셀프 체크리스트

원본 양식의 번호와 판정 기준을 적용했다. 2026-11-20 셀프 점검 결과는 **통과 31 · 실패 0 · 미확인 0 · 해당없음 1**이다. 2번과 14번의 수정 후 회귀 시험 및 전체 검증을 다시 실행해 27번 종합 판정에 반영했다. [재현 시험](tests/verify_checklist.py) [작성한 엑셀 원본](셀프체크리스트.xlsx)

| 번호 | 확인 항목 | 판정 | 결과와 증빙 |
|---:|---|---|---|
| 1 | 등록·성공·실패 계약 | 통과 | 외부 4종 정상·입력 오류·키 누락을 확인했다. 로컬 4종은 목록 HTTP 오류, 색인 누락, 기간·동의 오류를 각 계약으로 검증했다. [증빙](docs/evidence/checklist.json) |
| 2 | 기본 날짜·실제 범위 | 통과 | 기본 7일과 요청·실제 조회 범위를 확인했다. 11/29~12/2 요청 시 조회 가능한 11/29~11/30을 경기 목록·추천·캐시 응답에 표시했다. [증빙](docs/evidence/checklist.json) |
| 3 | 후보 ID·누락 속성 | 통과 | 경기 ID를 경로 입력에 전달했다. 이동 초를 누락시키자 허용 1,800초만 계산하고 판단을 보류했다. [증빙](docs/evidence/checklist.json) |
| 4 | 보조 장소 검색 | 통과 | 대전역 실조회 결과와 장소 필드를 대조했다. 빈 검색은 NO_RESULT, 쿼터 초과는 RATE_LIMITED였다. [증빙](tests/verify_providers.py) |
| 5 | 조건 추출·추가 질문 | 통과 | 대표 발화에서 팀·일시·장소·여유를 추출했다. 팀만 주면 날짜·출발지·출발 시각·여유를 되물었다. [증빙](docs/evidence/checklist.json) |
| 6 | 계획과 그래프 분기 | 통과 | 직행은 경기→경로→예보 순서였다. 사용법은 Tool 0회였고 실제 그래프 노드 목록도 대조했다. [증빙](docs/evidence/scenario-traces.json) |
| 7 | 도구 연결·부분 실패 | 통과 | 경기 ID·좌표·시각을 다음 조회로 전달했다. 예보 예외 뒤 경로와 후속 요청이 정상 처리됐다. [증빙](tests/verify.py) |
| 8 | 제약 계산과 근거 | 통과 | 16:25 도착은 16:30 마감보다 5분 이르다. 이동 초가 없으면 허용 시간만 계산했고 예상 도착을 만들지 않았다. [증빙](docs/evidence/checklist.json) |
| 9 | 대안·결과 재사용 | 통과 | 출발을 30분 늦추자 이전 결과를 재사용하고 바뀐 출발 시각으로 경로를 재조회해 일요일을 선택했다. [증빙](docs/evidence/replan-log.json) |
| 10 | 재계획 상한 | 통과 | 23시 출발 조건에서 최초 후보와 대안 3건 평가 후 종료 사유를 반환했다. [증빙](docs/evidence/scenario-traces.json) |
| 11 | 메모리 갱신 | 통과 | 후속 발화에서 출발 16:30과 선택 식사를 반영하고 팀·장소·주말 범위·30분 여유를 유지했다. [증빙](docs/evidence/replan-log.json) |
| 12 | 추천·제외 근거 | 통과 | 추천 경기·예보·경로와 토요일 후보의 도착 마감 초과 사유를 확인했다. [증빙](docs/evidence/replan-log.json) |
| 13 | 전문가 안내 | 해당없음 | 스포츠 관람 동선 도메인으로 건강·금융 판단을 제공하지 않는다. [증빙](README.md) |
| 14 | 로그 격리·모델 판단 이유 | 통과 | 모의 GMS 도움말 분류의 선택 의도와 한 문장 근거가 대화 이벤트 및 세션별 SQLite 로그에 같은 순번으로 남았다. [증빙](docs/evidence/checklist.json) |
| 15 | 로거 분리 | 통과 | 구독자를 분리해도 관람 계획을 완성했고 저장 로그는 빈 목록이었다. [증빙](tests/verify.py) |
| 16 | 수집 중 모델 호출 | 통과 | 정상 요청의 원본 이벤트 수집·저장 과정에서 로깅 Agent 모델 호출이 없었다. [증빙](docs/evidence/normal-log.json) |
| 17 | 원본 보존·저장 장애 | 통과 | 발행·저장 이벤트가 일치했다. 저장 구독자 예외를 주입해도 응답은 ready, 감사 판정은 근거 부족이었다. [증빙](docs/evidence/checklist.json) |
| 18 | 로그 조회·삭제 | 통과 | 목록·순서별 상세·삭제를 확인했다. 상세 경로의 OpenAPI 메서드는 GET과 DELETE였다. [증빙](tests/verify.py) |
| 19 | 저장·충돌 | 통과 | 동일 요청 동시 저장은 한 ID였고, 시간이 겹치는 별도 계획도 저장되며 conflicts에 기존 ID를 반환했다. [증빙](tests/verify.py) |
| 20 | 화면 수정·삭제 | 통과 | 브라우저에서 구장을 수정해 목록에 반영된 것을 확인하고 삭제 후 빈 목록을 확인했다. [증빙](docs/screenshots/04-plans.png) |
| 21 | API·화면 연결 | 통과 | OpenAPI와 요청·응답 모델을 대조했다. 브라우저 대화 결과와 계획 저장·수정·삭제를 확인했다. [증빙](docs/screenshots/06-openapi.png) |
| 22 | 처리 상태·실패·재계획 화면 | 통과 | 처리 중, 예보 누락, GMS 키 누락, 재계획 지점을 화면으로 확인했다. 기능별 실행 화면의 처리 중·부분 실패·키 누락·재계획 사진 참조. [증빙](docs/screenshots/15-replan.png) |
| 23 | 대표 시나리오 5종 | 통과 | 10건에서 답변·순번·도구·재계획·시간을 기록했다. 테스트 실행 10.5~362.6ms, 기대 상태·재계획 횟수 일치. [증빙](docs/evidence/scenario-traces.json) |
| 24 | 전체 로그 샘플 | 통과 | 정상 요청과 재계획 요청의 전체 로그를 각각 normal-log.json과 replan-log.json에 첨부했다. [증빙](docs/evidence/normal-log.json) |
| 25 | 키·오류 노출 | 통과 | 제출 파일에서 설정 키 원문·URL 인코딩 일치 0건. 입력·이벤트 마스킹과 키 미설정 화면을 확인했다. [증빙](docs/screenshots/13-key-missing.png) |
| 26 | 구조·이용 조건 | 통과 | frontend와 backend, Agent와 Tool 모듈을 확인했고 공급자별 공식 출처·쿼터·이용 조건을 대조했다. [증빙](docs/providers.md) |
| 27 | 제출물·전체 필수 통과 | 통과 | 2번·14번 회귀 시험, 대표 요청 10건, 공급자·심화·RAG·캘린더 시험을 통과했다. 문서·소스·화면·로그·엑셀을 대조했다. [증빙](README.md) |
| 28 | 이상 판정·진단 | 통과 | 반복·계획 밖 호출·과도한 재계획을 각각 식별했다. 근거 없음은 판정 보류, 정상은 진단 모델 0회였다. [증빙](tests/verify_advanced.py) |
| 29 | 세 Agent의 메시지·피드백 | 통과 | 작업과 수행 결과가 기록됐다. 감사 경고와 Worker의 재계획 요청이 각각 Planner 작업 변경으로 이어졌다. [증빙](tests/verify_advanced.py) |
| 30 | Worker의 조건부 재시도 | 통과 | 정상·키 오류·누락 조건은 Worker 모델 0회. 빈 식당 검색은 고정 인자를 유지한 채 검색어만 바꿔 재시도했다. [증빙](tests/verify_advanced.py) |
| 31 | RAG·색인 누락 | 통과 | 규칙·선수 질문에서 근거 문서와 출처를 반환했고 색인 제거 시 NO_INDEX를 확인했다. [증빙](tests/verify_rag.py) |
| 32 | 캘린더 구현체·충돌 | 통과 | 로컬 조회·동의 등록, 저장 ID 기반 제목·시각, 충돌 후보 제외를 확인했다. Google 계약은 모의 HTTP로 검증했다. [증빙](tests/verify_calendar.py) |
