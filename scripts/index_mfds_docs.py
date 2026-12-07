"""
허가 원문 색인 — API 호출 없이 data/raw/details.json에서
임베딩 사용량을 줄이려고 기본은 '필수 포함 제품 + 이미 질문한 약'만, --all이면 180건 전부

    python -m scripts.index_mfds_docs
    python -m scripts.index_mfds_docs --all
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from data_prep.mfds_docs import build_mfds_docs
from vectorstore.doc_index import index_documents


def index_mfds(cfg=None, all_items=False):
    """→ (약 수, 문서 수, 청크 수)"""
    cfg = cfg or load_settings()
    data = Path(cfg["paths"]["data_dir"])
    items = json.loads((data / "processed" / "drugs.json").read_text(encoding="utf-8"))
    details = json.loads((data / "raw" / "details.json").read_text(encoding="utf-8"))

    if not all_items:
        log_path = Path(cfg["paths"]["cache_dir"]) / "collect_log.json"
        asked = set(json.loads(log_path.read_text(encoding="utf-8"))) if log_path.exists() else set()
        must = cfg["items"].get("must_include", [])
        items = [it for it in items if it["itemSeq"] in asked or any(m in it["itemName"] for m in must)]

    n_items = n_docs = n_chunks = 0
    for it in items:
        docs = build_mfds_docs(it["itemSeq"], it["itemName"], details.get(it["itemSeq"]))
        if docs:
            n_chunks += index_documents(it["itemSeq"], it["itemName"], docs, cfg)
            n_items += 1
            n_docs += len(docs)
    return n_items, n_docs, n_chunks


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="선정된 180건 전부")
    n_items, n_docs, n_chunks = index_mfds(all_items=ap.parse_args().all)
    print(f"허가 원문 색인: 약 {n_items}개, 문서 {n_docs}개 → 청크 {n_chunks}개")
