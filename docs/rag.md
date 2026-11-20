# 2회차 KBO 지식 검색

“ABS 높이 기준을 알려줘”라고 입력하면 검색 도구가 근거 문서의 본문, 제목, 문서 ID, 수집 기준일, 원출처를 돌려준다. 선수 프로필과 규칙은 **2026년 10월 21일 스냅샷**이다. 특정 날짜의 경기 개최 여부는 일정 조회 도구가 확인한다.

## 재사용한 데이터와 색인

다운로드의 `coreproject_rag_baseball-master.zip`과 바탕 화면의 같은 이름 프로젝트에 2회차 데이터 3종, Chroma 구축 코드 `kbo_index.py`, 설정 `kbo_config.py`가 있었다. 이 위치와 기존 프로젝트의 기본 캐시에는 당시 생성한 `chroma.sqlite3`가 없었다.

| 경로 | 검색 방식과 근거 | 자격 증명 |
|---|---|---|
| `backend/assets/kbo-round2.json.gz` | 기존 `baseball_rules.json`에서 출처가 있는 규칙 요약 139개, `kbo_players.json`과 `external_documents.json`에서 공식 프로필과 연결되는 선수 943명을 색인했다. 상충하는 엔트리 인원 규칙 1개는 제외했다. 한국어 단어·구단·이름·규칙 키워드로 계산한 TF-IDF 벡터 사이의 코사인 유사도로 검색한다. | 오프라인 실행 |
| `data/round2-chroma` | 기존 프로젝트의 공개 규칙 자료 4개를 원래 분할기와 청크 규격(1,000자, 중첩 200자)으로 나누고 원래 문서 ID 규칙으로 재구축한 `kbo_external_docs` 컬렉션이다. GMS `text-embedding-3-small`로 21개 청크를 실제 임베딩했다. | GMS |
| 기존 과제에서 별도로 보관한 Chroma 폴더 | 해당 폴더를 지정하면 `kbo_external_docs`와 `kbo_metadata` 중 데이터가 있는 컬렉션에 질의 임베딩을 직접 전달한다. 사용자 지정 컬렉션명과 모델은 이전 설정과 일치시켜야 한다. | 원래 임베딩 모델을 제공하는 GMS |

두 검색 방식 모두 `RagQuery`와 `RagResult`를 사용한다. `query`는 1~600자, `top_k`는 1~5개로 기본 3개다. `matches`는 점수 내림차순이며 각 결과에 문서 ID, 출처 링크, 본문, 기준일, 가능한 경우 PDF 페이지가 있다. Chroma 방식은 정규화된 임베딩에 대한 제곱 L2 거리를 코사인 유사도로 환산한다. `NO_RESULT`는 근거 부족, `NO_INDEX`는 지정한 색인을 찾거나 읽지 못한 경우다. [Chroma 클라이언트](https://docs.trychroma.com/reference/python)

기본 설정에서 테스트 모드는 로컬 색인, 실연동 모드는 재구축한 Chroma가 있으면 그 DB를 사용한다. 재구축한 컬렉션에는 KBO 공식야구규칙, 리그 규정, 주요 규정·규칙, 공식 기록용어가 들어 있다. 실연동 모드의 선수 검색과 Chroma에 근거가 없는 질문에는 로컬 색인을 사용한다. Chroma가 없는 설치에서도 동봉한 로컬 색인을 쓸 수 있다. `KBO_RAG_INDEX`를 명시하면 모든 모드에서 해당 색인을 사용하며, 경로 오류는 화면과 로그에 표시한다.

## Chroma 열기

프로젝트 루트 PowerShell에서 실행한다. 이전과 같은 Chroma 1.5.9를 사용하며, 청크 분할기는 재구축에 사용한다.

```powershell
.\.venv\Scripts\python -m pip install -c requirements.txt chromadb==1.5.9 langchain-text-splitters==1.1.3
```

`backend/.env`의 `KBO_RAG_INDEX`에 Chroma 폴더를 설정하고 서버를 재시작한다. 다른 곳에 보관한 이전 DB의 사본도 지정할 수 있다. 기존 `GMS_KEY`와 `GMS_BASE_URL`을 사용하며, 필요 시 이전 설정의 `KBO_EMBEDDING_MODEL`, `KBO_METADATA_COLLECTION`, `KBO_EXTERNAL_COLLECTION`을 적용한다.

```dotenv
KBO_RAG_INDEX=data/round2-chroma
```

## 재구축 및 검증

아래 `$dataset`은 압축을 해제한 2회차 프로젝트의 `dataset` 폴더다. 첫 번째 빌드 명령은 로컬 색인을 재현한다. 두 번째는 교육용 GMS에 이전 프로젝트의 **공개 규칙 자료 4개의 요약·짧은 발췌**를 한 번에 전달한다. 출력 폴더가 이미 있으면 빌드를 중단한다.

```powershell
$dataset = "$env:USERPROFILE\Desktop\coreproject_rag_baseball-master\dataset"
.\.venv\Scripts\python -m scripts.build_rag_index --dataset $dataset
.\.venv\Scripts\python -m scripts.build_rag_index --dataset $dataset --chroma --output data/round2-chroma-rebuild
.\.venv\Scripts\python -m tests.verify_rag
.\.venv\Scripts\python -m tests.verify_rag --chroma data/round2-chroma-rebuild
```

오프라인 테스트 6개에서 실제 ABS 규칙 ID, 류현진 프로필과 수집 기준일, 조사·붙여쓰기, 관련 근거가 없는 질문, 빈·누락 색인 및 입력 범위와 모드별 색인 선택을 확인했다. 2026-11-20에는 GMS 실임베딩과 재구축한 Chroma DB에 대한 유사도 검색도 실행했다. ABS 높이 기준 질문의 1위 결과는 `external:kbo_2026_changes:1`이었으며, 선수 신장의 55.75%와 27.04%를 설명하는 근거를 반환했다. [실행 증빙](evidence/rag-live.json) · [해당 근거의 KBO 원출처](https://www.koreabaseball.com/Kbo/League/GameManage2026.aspx)
