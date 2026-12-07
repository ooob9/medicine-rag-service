"""
외부 문서 청킹·색인
- 청크 크기·중복 길이는 config.yaml (chunking)
- drug_docs 컬렉션, 청크 ID = 품목기준코드:문서ID:순번
"""
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from settings import load_settings
from vectorstore import store
from vectorstore.schema import DOCS_COLLECTION, SOURCE_WIKI, build_doc_metadata, doc_chunk_id


def make_splitter(cfg=None):
    cfg = cfg or load_settings()
    ch = cfg["chunking"]
    return RecursiveCharacterTextSplitter(
        chunk_size=ch["chunk_size"],
        chunk_overlap=ch["chunk_overlap"],
        # 절 → 문단 → 줄 → 한국어 문장 끝 → 공백 순으로 자른다
        separators=["\n== ", "\n\n", "\n", "다. ", ". ", " ", ""],
        keep_separator="end",
    )


def chunk_document(item_id, item_name, doc, splitter):
    """문서 1개 → (Document 리스트, ID 리스트). 청크 앞에 문서 제목을 붙여 무슨 문서인지 알 수 있게 한다"""
    pieces = [p.strip() for p in splitter.split_text(doc["text"]) if p.strip()]
    docs, ids = [], []
    for i, piece in enumerate(pieces):
        docs.append(Document(
            page_content=f"[{doc['title']}]\n{piece}",
            metadata=build_doc_metadata(
                item_id=item_id, item_name=item_name, doc_id=doc["doc_id"],
                title=doc["title"], url=doc["url"], query=doc.get("query"),
                ingredient=doc.get("query") if doc.get("forced") else None,
                chunk_index=i,
                source_type=doc.get("source_type", SOURCE_WIKI),
            ),
        ))
        ids.append(doc_chunk_id(item_id, doc["doc_id"], i))
    return docs, ids


def index_documents(item_id, item_name, docs, cfg=None) -> int:
    """수집한 문서들을 청킹해 drug_docs에 저장. 같은 ID는 덮어쓴다. → 저장한 청크 수"""
    cfg = cfg or load_settings()
    if not docs:
        return 0
    splitter = make_splitter(cfg)
    all_docs, all_ids = [], []
    for d in docs:
        ds, ids = chunk_document(item_id, item_name, d, splitter)
        all_docs += ds
        all_ids += ids
    store.get_store(DOCS_COLLECTION, cfg).add_documents(all_docs, ids=all_ids)
    return len(all_ids)


def item_doc_titles(item_id, cfg=None) -> list[str]:
    """이 약으로 색인된 문서 제목 목록 (화면 사이드바용, 임베딩 호출 없음)"""
    if store.count(DOCS_COLLECTION, cfg) == 0:
        return []
    col = store.get_client(cfg).get_collection(DOCS_COLLECTION)
    got = col.get(where={"item_id": str(item_id)}, include=["metadatas"])
    return list(dict.fromkeys(m["title"] for m in got["metadatas"]))
