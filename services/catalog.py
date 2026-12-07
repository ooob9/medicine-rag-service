"""
색인된 의약품 목록 (화면의 약 선택, 특화 기능에서 사용)
drug_meta 컬렉션의 메타데이터만 읽는다 — 임베딩·API 호출 없음
"""
from vectorstore import store
from vectorstore.schema import META_COLLECTION


def _split(value):
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def list_items(cfg=None) -> list[dict]:
    """[{"item_id", "item_name", "entp_name", "category", "ingredients": [...]}] 제품명 순"""
    if store.count(META_COLLECTION, cfg) == 0:
        return []
    col = store.get_client(cfg).get_collection(META_COLLECTION)
    metas = col.get(include=["metadatas"])["metadatas"]
    items = [{
        "item_id": m["item_id"],
        "item_name": m.get("item_name", ""),
        "entp_name": m.get("entp_name", ""),
        "category": m.get("category", ""),
        "ingredients": _split(m.get("ingredients")),
        "url": m.get("url", ""),
    } for m in metas]
    return sorted(items, key=lambda x: x["item_name"])
