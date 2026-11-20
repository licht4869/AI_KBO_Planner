"""Offline RAG checks. Use --chroma PATH to additionally verify a real index and GMS query."""
import argparse
import gzip
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

from backend import rag


class PortableIndex(unittest.TestCase):
    def setUp(self):
        override = patch.dict(os.environ, {"KBO_RAG_INDEX": str(rag.DEFAULT_INDEX)})
        override.start()
        self.addCleanup(override.stop)

    def test_actual_round_two_rule(self):
        result = rag.search_kbo_knowledge("ABS 높이 기준은?", 1)
        p = result["data"]["matches"][0]
        self.assertEqual(p["document_id"], "KBO2026_RULE_081")
        self.assertIn("55.75%", p["text"])
        self.assertTrue(p["source_url"].startswith("https://"))

    def test_player_provenance(self):
        p = rag.search_kbo_knowledge("류현진 프로필")["data"]["matches"][0]
        self.assertEqual(p["as_of"], "2026-10-21")
        self.assertIn("류현진", p["text"])
        self.assertIn("koreabaseball.com", p["source_url"])

    def test_korean_queries(self):
        for query, part in [("피치클락이 뭐야?", "피치클락"), ("우천취소 규정", "우천")]:
            with self.subTest(query=query):
                self.assertIn(part, rag.search_kbo_knowledge(query)["data"]["matches"][0]["title"])

    def test_missing_and_empty_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            empty = Path(directory) / "empty.json.gz"
            payload = json.dumps({"format":"kbo-round2-tfidf-v1", "documents":[], "idf":{}}).encode()
            empty.write_bytes(gzip.compress(payload))
            for path in [directory, empty, Path(directory)/"missing"]:
                with self.subTest(path=path), patch.dict(os.environ, {"KBO_RAG_INDEX":str(path)}):
                    self.assertEqual(rag.search_kbo_knowledge("ABS")["error"]["code"], "NO_INDEX")

    def test_no_evidence_and_bad_arguments(self):
        self.assertEqual(rag.search_kbo_knowledge("로켓 발사장 위치")["error"]["code"], "NO_RESULT")
        self.assertEqual(rag.search_kbo_knowledge(" ")["error"]["code"], "INVALID_INPUT")
        self.assertEqual(rag.search_kbo_knowledge("ABS", 0)["error"]["code"], "INVALID_INPUT")

    def test_live_auto_selects_native_rules_and_portable_players(self):
        with tempfile.TemporaryDirectory() as directory:
            native = Path(directory)
            (native / "chroma.sqlite3").touch()
            with patch.dict(os.environ, {"KBO_RAG_INDEX":""}), patch.object(rag, "DEFAULT_CHROMA", native), \
                    patch.object(rag, "chroma_search", return_value=rag.RagResult(retriever="Chroma", matches=[])) as search:
                player = rag.search_kbo_knowledge("류현진", mode="live")
                self.assertTrue(player["data"]["matches"][0]["document_id"].startswith("player:"))
                search.assert_not_called()
                rule = rag.search_kbo_knowledge("ABS 높이", mode="live")
                self.assertTrue(rule["ok"])
                search.assert_called_once()


def verify_live(index, evidence):
    with patch.dict(os.environ, {"KBO_RAG_INDEX":str(index.resolve())}):
        result = rag.search_kbo_knowledge("ABS 스트라이크 판정의 높이 기준과 선수 신장 비율", 3)
    if not result["ok"]:
        raise SystemExit(result["error"]["code"] + " " + result["error"]["message"])
    matches = result["data"]["matches"]
    assert any("ABS" in m["text"] for m in matches), "검색 상위 결과에 ABS 근거가 없습니다."
    summary = {"verification":"live", "retriever":result["data"]["retriever"],
               "queried_at":result["fetched_at"], "query":"ABS 스트라이크 판정의 높이 기준과 선수 신장 비율",
               "matches":[{**m, "text":m["text"][:320]} for m in matches]}
    if evidence:
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("Chroma + GMS verified:", [m["document_id"] for m in matches])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chroma", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    load_dotenv(rag.ROOT / "backend" / ".env")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PortableIndex)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.chroma:
        verify_live(args.chroma, args.evidence)
