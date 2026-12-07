"""
컬렉션 구조와 청크 식별자 규칙
설계 문서: docs/03_컬렉션.md

- drug_meta : 항목(의약품) 1건 = 청크 1개, ID = 품목기준코드
- drug_docs : 외부 문서 청크,        ID = 품목기준코드:문서ID:순번
"""
from datetime import date

META_COLLECTION = "drug_meta"
DOCS_COLLECTION = "drug_docs"

# 근거 표시에 쓰는 출처 유형
SOURCE_ITEM_META = "item_meta"
SOURCE_WIKI = "wiki"
SOURCE_MFDS_DOC = "mfds_doc"     # 허가 원문 (효능효과·용법용량·사용상의 주의사항)

SOURCE_LABELS = {
    SOURCE_ITEM_META: "의약품 정보(식약처)",
    SOURCE_WIKI: "위키백과",
    SOURCE_MFDS_DOC: "허가 원문(식약처)",
}

# 의약품안전나라 제품 상세 페이지 (근거의 원문 출처 링크)
NEDRUG_URL = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={item_id}"


# ── 청크 식별자 ──
def meta_chunk_id(item_id: str) -> str:
    """메타데이터 청크 ID = 품목기준코드 → 다시 색인해도 덮어쓰기만 일어난다"""
    return str(item_id)


def wiki_doc_id(page_id) -> str:
    """위키 문서 ID. 출처 종류를 접두어로 붙여 다른 출처와 겹치지 않게 한다"""
    return f"wiki-{page_id}"


def doc_chunk_id(item_id: str, doc_id: str, chunk_index: int) -> str:
    """
    외부 문서 청크 ID = 품목기준코드:문서ID:순번
    여러 약이 같은 문서(예: 아세트아미노펜)를 수집해도 품목기준코드가 달라 서로 덮어쓰지 않는다
    """
    return f"{item_id}:{doc_id}:{chunk_index}"


# ── 메타데이터 정리 ──
def sanitize(meta: dict) -> dict:
    """
    Chroma 메타데이터 값은 str/int/float/bool만 안전하다
    - None → 키 제거
    - list → ', '로 이어 붙인 문자열
    """
    clean = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            v = ", ".join(map(str, v))
        if not isinstance(v, (str, int, float, bool)):
            v = str(v)
        clean[k] = v
    return clean


def build_meta_metadata(item: dict) -> dict:
    """drug_meta 청크의 메타데이터"""
    item_id = str(item["itemSeq"])
    return sanitize({
        "item_id": item_id,
        "item_name": item.get("itemName"),
        "entp_name": item.get("entpName"),
        "category": item.get("category"),
        "ingredients": item.get("ingredients"),
        "ingredients_raw": item.get("ingredients_raw"),
        "ingredients_eng": item.get("ingredients_eng"),
        "ingredient_count": len(item.get("ingredients") or []),
        "source_type": SOURCE_ITEM_META,
        "source_label": SOURCE_LABELS[SOURCE_ITEM_META],
        "title": item.get("itemName"),
        "url": NEDRUG_URL.format(item_id=item_id),
        "indexed_at": date.today().isoformat(),
    })


def build_doc_metadata(*, item_id, item_name, doc_id, title, url,
                       query, ingredient, chunk_index,
                       source_type=SOURCE_WIKI) -> dict:
    """drug_docs 청크의 메타데이터"""
    return sanitize({
        "item_id": str(item_id),          # 검색 범위를 이 약으로 좁히는 필터
        "item_name": item_name,
        "doc_id": doc_id,
        "title": title,
        "url": url,
        "query": query,                   # 이 문서를 찾은 검색어
        "ingredient": ingredient,         # 연결된 주성분
        "chunk_index": chunk_index,
        "source_type": source_type,
        "source_label": SOURCE_LABELS.get(source_type, source_type),
        "collected_at": date.today().isoformat(),
    })


if __name__ == "__main__":
    item = {
        "itemSeq": "202106092",
        "itemName": "타이레놀정500밀리그람(아세트아미노펜)",
        "entpName": "켄뷰코리아판매유한회사",
        "category": "해열·진통",
        "ingredients": ["아세트아미노펜"],
        "ingredients_raw": ["아세트아미노펜"],
        "ingredients_eng": ["Acetaminophen"],
    }
    print("[drug_meta]")
    print(" id  :", meta_chunk_id(item["itemSeq"]))
    print(" meta:", build_meta_metadata(item))

    doc_id = wiki_doc_id(12345)
    print("\n[drug_docs]")
    for i in range(2):
        print(" id  :", doc_chunk_id(item["itemSeq"], doc_id, i))
    print(" meta:", build_doc_metadata(
        item_id=item["itemSeq"], item_name=item["itemName"], doc_id=doc_id,
        title="아세트아미노펜", url="https://ko.wikipedia.org/wiki/아세트아미노펜",
        query="아세트아미노펜", ingredient="아세트아미노펜", chunk_index=0))

    print("\n같은 문서, 다른 약 → ID 충돌 없음:",
          doc_chunk_id("202106092", doc_id, 0), "≠", doc_chunk_id("202106954", doc_id, 0))
