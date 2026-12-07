"""
유사도 검색 vs MMR 근거 비교

    python -m scripts.compare_search "타이레놀정500" "술 마시고 먹어도 돼?"
"""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from settings import load_settings
from rag.retrieve import search_doc_evidence
from services.catalog import list_items


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "타이레놀정500"
    question = sys.argv[2] if len(sys.argv) > 2 else "술 마시고 먹어도 돼?"
    item = next((it for it in list_items() if name in it["item_name"]), None)
    if not item:
        sys.exit(f"'{name}'이(가) 들어간 약이 색인에 없습니다.")
    query = f"{', '.join(item['ingredients'])} {question}"

    print(f"약: {item['item_name']}  /  질문: {question}\n")
    for mode in ("similarity", "mmr"):
        cfg = load_settings(overrides={"retrieval": {"search_type": mode}})
        evs = search_doc_evidence(item["item_id"], query, cfg)
        r = cfg["retrieval"]
        extra = f", fetch_k={r['mmr_fetch_k']}, lambda={r['mmr_lambda']}" if mode == "mmr" else ""
        print(f"[{mode}] top_k={r['top_k']}{extra}")
        for i, ev in enumerate(evs, 1):
            head = ev["content"].split("\n", 1)[-1].replace("\n", " ")[:45]
            print(f"  {i}. {ev['title']} #{ev['chunk_index']} ({ev['source_label']}) {head}…")
        print(f"  → 서로 다른 문서 {len({e['doc_id'] for e in evs})}개\n")


if __name__ == "__main__":
    main()
