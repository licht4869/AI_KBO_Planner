"""Rebuild round-two indexes from its dataset/ directory (no source project changes)."""
import argparse
import gzip
import hashlib
import json
import math
import os
import tempfile
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from backend.rag import DEFAULT_INDEX, ROOT, embed, words


def records(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def passages(dataset):
    rules = records(dataset / "baseball_rules.json")
    for rule in rules["rules"]:
        if rule["verification_status"] == "conflicting_official_sources":
            continue
        src = next((s for s in rule["sources"] if s.get("verified") and s.get("source_url")), None)
        if src:
            yield {"document_id": rule["rule_id"], "title": rule["title_ko"], "text": rule["description"],
                   "source": src["source_name"], "source_url": src["source_url"], "page": src.get("page_number"),
                   "as_of": rules["metadata"]["record_as_of"]}, " ".join(rule["keywords"])
    players = records(dataset / "kbo_players.json")["players"]
    external = {r["document_id"]: r for r in records(dataset / "external_documents.json")}
    positions = {"P":"투수","C":"포수","IF":"내야수","OF":"외야수","DH":"지명타자"}
    for p in players:
        doc = external.get("kbo_profile_" + p["player_id"])
        if not doc or not doc.get("summary") or not doc.get("source_url"):
            continue
        name = p["name_ko"]
        teams = ", ".join(t["team_name"] for t in p["teams"])
        role = positions.get(p["position"], p["position"]) or ""
        text = " ".join([f"{name} · {teams} {role}.", doc["summary"]])
        yield {"document_id": "player:" + p["player_id"], "title": f"{name} 선수 메타데이터",
               "text": text, "source": doc["source_name"], "source_url": doc["source_url"],
               "page": None, "as_of": p["record_as_of"]}, " ".join([name, teams, role, *(p.get("aliases") or [])])


def portable(dataset, target):
    docs = []
    frequency = Counter()
    for passage, keywords in passages(dataset):
        tokens = words(" ".join([passage["title"]] * 4 + [keywords] * 2 + [passage["text"]]))
        counts = Counter(tokens)
        frequency.update(counts.keys())
        docs.append({"passage": passage, "vector": counts})
    idf = {word: round(math.log((len(docs)+1)/(n+1)) + 1, 6) for word, n in frequency.items()}
    for doc in docs:
        scores = {w:(1+math.log(n))*idf[w] for w,n in doc["vector"].items()}
        norm = math.sqrt(sum(v*v for v in scores.values()))
        doc["vector"] = {w:round(weight/norm, 6) for w,weight in scores.items()}
    payload = json.dumps({"format": "kbo-round2-tfidf-v1", "documents": docs, "idf": idf},
                         ensure_ascii=False, separators=(",", ":")).encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(gzip.compress(payload, mtime=0))
    temp.replace(target)
    print(f"Portable index: {len(docs)} passages; SHA-256 {hashlib.sha256(payload).hexdigest()}")


def native(dataset, target):
    from chromadb import PersistentClient
    from chromadb.config import Settings
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    if target.exists():
        raise ValueError("새 출력 폴더를 지정해 주세요. 기존 Chroma 색인은 그대로 보존합니다.")
    selected = {"kbo_pdf_rules_2026", "kbo_pdf_league_2026", "kbo_2026_changes", "kbo_record_glossary"}
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    ids, texts, metas = [], [], []
    for doc in records(dataset / "external_documents.json"):
        if doc["document_id"] not in selected:
            continue
        raw = "\n".join(str(doc.get(k) or "") for k in ("title", "content", "summary", "usage_notes"))
        for i, text in enumerate(splitter.split_text(raw)):
            doc_id = f"external:{doc['document_id']}:{i}"
            ids.append(doc_id)
            texts.append(text)
            metas.append({"id":doc_id, "document_id":doc["document_id"], "title":doc["title"],
                          "source_type":doc["source_type"], "source_url":doc["source_url"],
                          "source_name":doc["source_name"], "retrieved_at":doc["retrieved_at"],
                          # A summary can cover many pages. Never label it with an inferred page.
                          "page_number":str(doc.get("page_number") or "")})
    if not texts or len(texts) > 64 or sum(map(len,texts)) > 30000:
        raise ValueError("2회차 공개 규칙 요약의 분량을 확인해 주세요.")
    vectors = embed(texts)
    client = PersistentClient(path=str(target), settings=Settings(anonymized_telemetry=False))
    collection = client.create_collection(os.getenv("KBO_EXTERNAL_COLLECTION") or "kbo_external_docs",
                                          embedding_function=None)
    collection.add(ids=ids, documents=texts, embeddings=vectors, metadatas=metas)
    if collection.count() != len(ids):
        raise RuntimeError("색인 수량이 일치하지 않습니다.")
    print(f"Chroma index: {len(ids)} chunks from four public round-two rule sources")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--chroma", action="store_true", help="GMS embeddings and original Chroma format")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    load_dotenv(ROOT / "backend" / ".env")
    if args.chroma:
        from backend.tools import ToolError
        try:
            native(args.dataset, args.output or ROOT / "data" / "round2-chroma")
        except ToolError as exc:
            raise SystemExit(exc.response["error"]["message"]) from None
    else:
        portable(args.dataset, args.output or DEFAULT_INDEX)
