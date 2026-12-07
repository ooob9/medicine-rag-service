"""
메타데이터 색인
data/processed/drugs.json → drug_meta 컬렉션 (항목 1건 = 청크 1개, ID = 품목기준코드)

실행 (프로젝트 루트에서)
    python -m scripts.index_meta                         # 색인 (다시 실행해도 덮어쓰기만)
    python -m scripts.index_meta --reset                 # 컬렉션을 비우고 새로 색인
    python -m scripts.index_meta --query "졸리지 않은 알레르기약"   # 색인 후 검색 확인
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_core.documents import Document

from settings import ConfigError, load_settings, missing_secrets
from vectorstore import store
from vectorstore.schema import META_COLLECTION, build_meta_metadata, meta_chunk_id

BATCH = 50


def main():
    parser = argparse.ArgumentParser(description="의약품 메타데이터 색인")
    parser.add_argument("--reset", action="store_true", help="컬렉션을 비우고 새로 색인")
    parser.add_argument("--query", help="색인 후 확인용 검색어")
    args = parser.parse_args()

    cfg = load_settings()

    missing = [k for k in missing_secrets() if k.startswith("OPENAI")]
    if missing:
        raise ConfigError(f".env에 다음 항목이 없습니다: {', '.join(missing)}")

    src = Path(cfg["paths"]["data_dir"]) / "processed" / "drugs.json"
    if not src.exists():
        raise ConfigError("data/processed/drugs.json이 없습니다. 먼저 python -m data_prep.load_drugs 를 실행하세요.")
    items = json.loads(src.read_text(encoding="utf-8"))

    if args.reset and store.delete_collection(META_COLLECTION, cfg):
        print(f"[초기화] {META_COLLECTION} 컬렉션 삭제")

    docs = [Document(page_content=it["text"], metadata=build_meta_metadata(it)) for it in items]
    ids = [meta_chunk_id(it["itemSeq"]) for it in items]

    before = store.count(META_COLLECTION, cfg)
    vs = store.get_store(META_COLLECTION, cfg)
    for i in range(0, len(docs), BATCH):
        vs.add_documents(docs[i:i + BATCH], ids=ids[i:i + BATCH])   # 같은 ID는 덮어쓰기
        print(f"  임베딩·저장 {min(i + BATCH, len(docs))}/{len(docs)}", end="\r")
    print()
    after = store.count(META_COLLECTION, cfg)

    print(f"\n[결과] 로드한 항목 {len(items)}건")
    print(f"       {META_COLLECTION} 청크 수: {before} → {after}")
    if after == len(items):
        print("       ✓ 로드 건수와 색인 청크 수가 같습니다.")
    else:
        print("       ! 건수가 다릅니다. 이전 선정 결과가 남아 있으면 --reset 으로 다시 색인하세요.")

    sample = vs.get(ids=[ids[0]])
    print(f"\n[예시] ID {ids[0]} 메타데이터")
    print(" ", sample["metadatas"][0])

    if args.query:
        print(f"\n[검색 확인] \"{args.query}\"")
        for doc in vs.similarity_search(args.query, k=5):
            m = doc.metadata
            print(f"  - {m['item_name']} | {m['category']} | {m['ingredients']}")


if __name__ == "__main__":
    try:
        main()
    except ConfigError as e:
        print(f"[설정 오류] {e}")
        sys.exit(1)
