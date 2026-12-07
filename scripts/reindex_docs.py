"""
외부 문서 다시 색인 (청크 크기 비교용, 검증 4.2)
위키 API는 다시 부르지 않고, 저장된 본문(data/cache/wiki_pages.json)과 수집 기록으로 drug_docs를 새로 만든다

    python -m scripts.reindex_docs                                # config.yaml 값으로
    python -m scripts.reindex_docs --chunk-size 500 --overlap 100 # 값만 바꿔서 비교
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from vectorstore import store
from vectorstore.doc_index import index_documents
from vectorstore.schema import DOCS_COLLECTION


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk-size", type=int)
    ap.add_argument("--overlap", type=int)
    args = ap.parse_args()

    over = {k: v for k, v in {"chunk_size": args.chunk_size, "chunk_overlap": args.overlap}.items() if v is not None}
    cfg = load_settings(overrides={"chunking": over} if over else None)
    cache = Path(cfg["paths"]["cache_dir"])
    log = json.loads((cache / "collect_log.json").read_text(encoding="utf-8"))
    pages = json.loads((cache / "wiki_pages.json").read_text(encoding="utf-8"))
    items = {it["itemSeq"]: it for it in json.loads(
        (Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json").read_text(encoding="utf-8"))}

    before = store.count(DOCS_COLLECTION, cfg)
    store.delete_collection(DOCS_COLLECTION, cfg)

    total = n_docs = 0
    for item_id, q2ids in log.items():
        docs = []
        for q, doc_ids in q2ids.items():
            for did in doc_ids:
                page = pages.get(did.replace("wiki-", ""))
                if page:
                    docs.append({**page, "doc_id": did, "query": q, "forced": False})
        name = items.get(item_id, {}).get("itemName", "")
        total += index_documents(item_id, name, docs, cfg)
        n_docs += len(docs)

    from scripts.index_mfds_docs import index_mfds
    m_items, m_docs, m_chunks = index_mfds(cfg)

    ch = cfg["chunking"]
    print(f"chunk_size={ch['chunk_size']}, chunk_overlap={ch['chunk_overlap']}")
    print(f"위키 문서 {n_docs}개 → 청크 {total}개")
    print(f"허가 원문 {m_docs}개 (약 {m_items}개) → 청크 {m_chunks}개")
    print(f"전체 청크 {total + m_chunks}개  (이전 {before}개)")


if __name__ == "__main__":
    main()
