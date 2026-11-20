# 외부 API와 데이터 출처

SSAFY GMS에서 `gpt-6.1-sol` 대화 응답과 웹 검색 실행을 확인했다. 검색된 과거 경기에서 홈·원정 구단, KST 시각, 상태와 출처 URL을 확인했다.

| 도구 | 인증과 요청 | 다음 단계로 전달하는 필드 | 한도·이용 조건 |
|---|---|---|---|
| `find_kbo_games` | GMS Responses API와 필수 `web_search` 도구. KBO·한화·네이버 스포츠 도메인에서 구단과 기간으로 검색한다. | 출처 URL을 검색 기록과 대조하고 날짜·구단을 검증한다. 경기 ID는 경기 시각과 두 구단으로 만든 서비스 내부 식별자다. 근거 부족은 `SEARCH_UNVERIFIED`로 안내한다. | GMS 계정의 모델 및 검색 쿼터를 따른다. [GMS](https://gms.ssafy.io/web/) · [웹 검색 및 출처 필드](https://developers.openai.com/api/docs/guides/tools-web-search) |
| `estimate_drive` | 카카오모빌리티 `/v1/future/directions`. `Authorization: KakaoAK` 뒤 REST 키를 붙이고 경도·위도 및 KST 출발 분을 전달한다. | `routes[0].result_code`가 0인 경로에서 `summary.duration` 초와 `distance` 미터를 읽어 요청의 경기 ID 및 조회 출발 시각과 연결한다. | 일 무료 5,000건. 앱의 유료 설정과 월간 제공량도 적용된다. [호출 규격](https://developers.kakaomobility.com/guide/navi-api/future) · [요금](https://developers.kakaomobility.com/price) |
| `get_stadium_forecast` | 공공데이터포털 단기예보 `getVilageFcst`. 디코딩 인증키는 HTTP 클라이언트가 쿼리에 한 번 인코딩한다. 최신 발표 회차와 구장 격자를 지정한다. | `fcstDate`, `fcstTime`이 비교 시각의 정시와 같은 행에서 `TMP` 기온과 `PTY` 강수형태를 추출한다. 모의 예보에는 강수확률도 있다. 2026년 기상청 격자자료 문서에 POP가 강수유무로 안내되어 실연동에서 검증 전 백분율로 해석하지 않는다. | 무료, 공공누리 제1유형 출처표시와 제3자 권리 주의. 상세 승인 트래픽은 공공데이터포털 활용 신청 내역에서 확인한다. [서비스·이용허락](https://www.data.go.kr/data/15084084/openapi.do) · [예보 시각과 변수](https://apihub.kma.go.kr/apiList.do?seqApi=10) |
| `search_places` | 카카오 로컬 `/v2/local/search/keyword.json`. REST 키. 식당은 `FD6`와 구장 반경을 지정한다. | `documents[].id/place_name/road_address_name/address_name/x/y/place_url`을 선택지와 다음 경로 조회에 사용한다. | 키워드 장소 검색 일 100,000건. 앱의 권한·전체 쿼터에 따르며 장소의 상세 링크를 제공한다. [호출 규격](https://developers.kakao.com/docs/ko/local/dev-guide) · [쿼터](https://developers.kakao.com/docs/ko/getting-started/quota) · [플랫폼 운영 정책](https://developers.kakao.com/terms/ko/site-policies) |

### 키 입력과 검증

1. 경기 웹 검색과 요청 분석에 같은 `GMS_KEY`를 사용한다.
2. 카카오디벨로퍼스의 앱 설정에서 REST API 키와 카카오맵 권한을 확인하고 `KAKAO_REST_API_KEY`에 입력한다. 길찾기와 장소 검색이 이 키를 공유한다. [시작하기](https://developers.kakaomobility.com/guide/navi-api/start)
3. 공공데이터포털에서 기상청 단기예보 조회서비스 활용을 신청하고 일반 인증키(Decoding)를 `KMA_SERVICE_KEY`에 입력한다. [활용신청](https://www.data.go.kr/data/15084084/openapi.do)
4. 교육 과정의 GMS 키를 `GMS_KEY`에 입력한다. 기본 모델은 `gpt-6.1-sol`이며 `KBO_MODEL`로 설정한다. 분석 및 Tool 선택은 `/chat/completions`, 웹 검색은 `/responses`를 사용한다. [SSAFY GMS](https://gms.ssafy.io/web/)
5. FastAPI를 재시작하고 화면의 실연동 모드에서 실행한다. 비시즌에는 이미 확정된 과거 일자를 경기 조회에 쓰고 미래 출발 시각과 발표 범위 내 경기 시각으로 길찾기와 날씨를 개별 확인한다. 빈 일정은 정상 경기 1건에 대한 필드 검증으로 집계하지 않는다.

### 좌표·시각 기준

- 대전 한화생명 볼파크의 주소는 대전광역시 중구 대종로 373이다. 구장 대표 지점은 경도 127.43127, 위도 36.31618이며 5km Lambert 예보 격자는 (68, 100)이다. 구장 대표 지점까지 계산한 자동차 예상 시각에는 주차·입장 소요가 포함되지 않는다. 구장 이름이 등록된 별칭과 일치할 때만 이 지점을 연결한다. [한국관광공사](https://english.visitkorea.or.kr/svc/contents/contentsView.do?vcontsId=248219) · [좌표 © OpenStreetMap 기여자](https://www.openstreetmap.org/way/1467519889)
- 기본 출발지 ‘대전역’은 대전교통공사가 공개한 대전역 1번 출구 지상 좌표(경도 127.4327435, 위도 36.3314374)다. [대전교통공사 위치 자료](https://www.data.go.kr/data/15043922/fileData.do)
- 단기예보는 KST 02시부터 3시간 간격으로 발표하며 코드에서는 발표 후 10분부터 새 회차를 조회한다. 02~14시 회차는 글피 자정, 17~23시 회차는 그글피 자정까지 비교한다. 범위 밖이면 `FORECAST_UNAVAILABLE`, 범위 안에서 해당 시각 자료가 없으면 `NO_RESULT`를 돌려준다. [기상청 예보기간 확대 안내](https://apihub.kma.go.kr/apiList.do?seqApi=10)
- 테스트 제공자는 2026-11-19 기준 11월 30일까지 가상의 한화 홈경기를 생성한다. 토요일은 17시, 다른 요일은 18시 시작이며 직행 25분, 경유 구간당 15분이다. 11월 23일 예보는 일부 실패 시연용으로 비어 있다. 가상 경기 ID에는 `demo-` 접두사가 붙는다.

### 기획 검증 상태

실제 키로 GMS 대화·경기 검색, 카카오 장소·경로 조회, 기상청 단기예보 응답을 확인했다. 대전역 검색 결과는 5건, 대전역에서 구장까지의 미래 운행 예측은 3,881m·892초, 2026-11-20 16시 구장 예보는 4°C였다. GMS는 검색 근거가 부족한 시도에서 판단을 보류했고, 출처를 확인한 조회에서 2025-10-29 18:30 LG 원정·한화 홈경기를 반환했다.

2026-11-19에 카카오 공식 일간 무료 제공량(미래 길찾기 5,000건, 키워드 검색 100,000건)과 기상청 출처표시 조건을 대조했다. 카카오맵 무료 쿼터 적용 여부는 계정의 앱 설정에 따른다. HTTP 429 또는 기상청 한도 초과 응답이 발생하면 해당 Tool의 재호출을 현재 요청에서 중단한다. GMS의 잔여 한도 및 교육 계정별 약정은 공개 문서만으로 확인할 수 없다. [카카오 공식 쿼터](https://developers.kakao.com/docs/ko/getting-started/quota) · [기상청 이용허락](https://www.data.go.kr/data/15084084/openapi.do)
