"""Read round-two KBO evidence from a portable vector index or its Chroma collections."""
from __future__ import annotations

import gzip
import json
import math
import os
import re
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX = ROOT / "backend" / "assets" / "kbo-round2.json.gz"
DEFAULT_CHROMA = ROOT / "data" / "round2-chroma"
SOURCE = "2회차 KBO 지식 검색"


class RagQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=600)
    top_k: int = Field(default=3, ge=1, le=5)


class Passage(BaseModel):
    document_id: str
    title: str
    text: str
    source: str
    source_url: str
    page: int | None = None
    as_of: str = ""
    score: float


class RagResult(BaseModel):
    matches: list[Passage]
    retriever: str


def words(text: str):
    tokens = re.findall(r"[가-힣]+|[a-z]+|\d+(?:\.\d+)?", text.lower())
    stop = {"알려줘", "설명해줘", "궁금해", "대해서", "검색", "자료", "문서", "알려주세요",
            "어떻게", "무엇", "인가요", "뭐야", "프로필", "규칙", "규정", "kbo", "선수", "자세히"}
    result = []
    for token in tokens:
        token = re.sub(r"(?<=[가-힣])(?:에서는|으로는|에서|에게|으로|이란|이야|인가요|인지|랑|은|는|을|를|의|와|과)$", "", token)
        if len(token) > 1 and token not in stop:
            result.append(token)
    return result


@lru_cache(maxsize=2)
def load_portable(path: Path, modified: int):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        index = json.load(f)
    if index["format"] != "kbo-round2-tfidf-v1":
        raise ValueError("format")
    return index


def local_search(path: Path, request: RagQuery):
    index = load_portable(path, path.stat().st_mtime_ns)
    if not index["documents"]:
        return None
    query = request.query.replace("우천취소", "우천 연기").replace("우천 취소", "우천 연기")
    query = query.replace("주자가 없", "무주자 ").replace("주자가 있", "유주자 ")
    terms = [t[:-1] if t not in index["idf"] and t.endswith(("이", "가", "도")) and t[:-1] in index["idf"] else t
             for t in words(query)]
    if not terms or sum(t in index["idf"] for t in terms) / len(terms) < .4:
        return RagResult(retriever="2회차 문서 · 로컬 TF-IDF 코사인", matches=[])
    counts = Counter(terms)
    weights = {w: (1 + math.log(n)) * index["idf"][w]
               for w, n in counts.items() if w in index["idf"]}
    norm = math.sqrt(sum(v*v for v in weights.values()))
    ranked = []
    if norm:
        for row in index["documents"]:
            score = sum(value * row["vector"].get(term, 0.0) for term, value in weights.items()) / norm
            if score >= 0.13:
                ranked.append((score, row["passage"]))
    ranked.sort(key=lambda pair: -pair[0])
    return RagResult(retriever="2회차 문서 · 로컬 TF-IDF 코사인",
                     matches=[Passage(**p, score=round(s, 4)) for s, p in ranked[:request.top_k]])


def embed(texts):
    from .tools import gms_config, request

    base, _, headers = gms_config()
    payload = {"model": os.getenv("KBO_EMBEDDING_MODEL") or "text-embedding-3-small", "input": texts}
    result = request("POST", base + "/embeddings", headers=headers, json=payload)
    rows = sorted(result["data"], key=lambda item: item["index"])
    if len(rows) != len(texts):
        raise ValueError("embedding count")
    return [r["embedding"] for r in rows]


def chroma_search(path: Path, request: RagQuery):
    from chromadb import PersistentClient
    from chromadb.config import Settings

    client = PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
    available = {c.name for c in client.list_collections()}
    names = (os.getenv("KBO_METADATA_COLLECTION") or "kbo_metadata",
             os.getenv("KBO_EXTERNAL_COLLECTION") or "kbo_external_docs")
    collections = [client.get_collection(name, embedding_function=None) for name in names if name in available]
    populated = [(c, c.count()) for c in collections]
    populated = [(c, n) for c, n in populated if n]
    if not populated:
        return None
    vector = embed([request.query])
    matches = []
    for collection, count in populated:
        result = collection.query(query_embeddings=vector, n_results=min(count, request.top_k),
                                  include=["metadatas", "documents", "distances"])
        for doc_id, text, meta, distance in zip(result["ids"][0], result["documents"][0],
                                               result["metadatas"][0], result["distances"][0]):
            meta = meta or {}
            url = meta.get("source_url") or ""
            if not text or not url.startswith(("https://", "http://")):
                continue
            # Original Chroma collections default to squared L2 on normalized OpenAI vectors.
            # Keep weak nearest neighbours from becoming unsupported factual answers.
            if distance > 1.5:
                continue
            page = str(meta.get("page_number") or "")
            if meta.get("document_id") in ("kbo_pdf_rules_2026", "kbo_pdf_league_2026"):
                page = ""  # The document-level locator does not identify a summary chunk's page.
            matches.append(Passage(document_id=doc_id, title=meta.get("title") or doc_id,
                                   text=text[:1000], source=meta.get("source_name") or "2회차 KBO 자료",
                                   source_url=url, page=int(page) if page.isdigit() else None,
                                   as_of=(meta.get("record_as_of") or meta.get("retrieved_at") or "")[:10],
                                   score=round(1 - distance / 2, 4)))
    matches.sort(key=lambda row: -row.score)
    return RagResult(matches=matches[:request.top_k], retriever="2회차 Chroma · GMS 임베딩")


def failure(code, message):
    return {"ok": False, "error": {"code": code, "message": message, "retryable": False}}


def search_kbo_knowledge(query: str, top_k: int = 3, *, mode: str = "demo"):
    from .tools import ToolError

    try:
        args = RagQuery(query=query, top_k=top_k)
    except ValidationError:
        return failure("INVALID_INPUT", "검색어는 1~600자, 결과 수는 1~5개로 입력해 주세요.")
    override = (os.getenv("KBO_RAG_INDEX") or "").strip()
    automatic_chroma = not override and mode == "live" and (DEFAULT_CHROMA / "chroma.sqlite3").is_file()
    path = ROOT / override if override else (DEFAULT_CHROMA if automatic_chroma else DEFAULT_INDEX)
    missing = failure("NO_INDEX", "KBO_RAG_INDEX에서 조회할 2회차 검색 색인을 찾지 못했습니다.")
    try:
        if path.is_dir():
            if not (path / "chroma.sqlite3").is_file():
                return missing
            portable = local_search(DEFAULT_INDEX, args) if automatic_chroma and DEFAULT_INDEX.is_file() else None
            # The reconstructed Chroma only includes rule sources. Named-player questions
            # use sourced player metadata from the portable index in this configuration.
            if portable and portable.matches and portable.matches[0].document_id.startswith("player:"):
                result = portable
            else:
                result = chroma_search(path, args)
                if automatic_chroma and (result is None or not result.matches) and portable and portable.matches:
                    result = portable
        elif path.is_file() and path.stat().st_size:
            result = local_search(path, args)
        else:
            return missing
    except ToolError as exc:
        return exc.response
    except ImportError:
        return failure("NO_INDEX", "이전 Chroma 색인을 열려면 chromadb==1.5.9를 설치해 주세요.")
    except (OSError, EOFError, KeyError, ValueError, TypeError):
        return failure("NO_INDEX", "2회차 검색 색인의 형식 또는 임베딩 설정을 확인해 주세요.")
    except Exception:
        return failure("RAG_UNAVAILABLE", "이전 검색 컬렉션을 열 수 없습니다. 색인과 모델 설정을 확인해 주세요.")
    if result is None:
        return missing
    if not result.matches:
        return failure("NO_RESULT", "2회차 자료에서 이 질문을 뒷받침할 검색 결과를 찾지 못했습니다.")
    return {"ok": True, "data": result.model_dump(), "source": SOURCE,
            "fetched_at": datetime.now(timezone.utc).isoformat()}
