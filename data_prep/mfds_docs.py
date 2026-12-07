"""
허가 원문 → 외부 문서
허가정보 상세 API의 EE_DOC_DATA(효능효과), UD_DOC_DATA(용법용량), NB_DOC_DATA(사용상의 주의사항)는
e약은요보다 자세한 허가 원문이다. 적재 때 이미 받아 둔 data/raw/details.json에서 꺼내므로 API를 다시 부르지 않는다.

위키와 다르게 처리하는 점
- 수집: 검색·선별(프롬프트 1·2) 없이 항상 전부 사용 — 약 자체의 공식 문서라서
- 청킹: 효능효과·용법용량·주의사항을 각각 별도 문서로 나눠 자른다 — 한 청크에 용법과 주의사항이 섞이지 않게
"""
import html
import re

from vectorstore.schema import NEDRUG_URL, SOURCE_MFDS_DOC

DOC_FIELDS = [
    ("EE_DOC_DATA", "효능효과", "ee"),
    ("UD_DOC_DATA", "용법용량", "ud"),
    ("NB_DOC_DATA", "사용상의 주의사항", "nb"),
]
_TOKEN = re.compile(r'<ARTICLE\s+title="([^"]*)"|<PARAGRAPH[^>]*>(.*?)</PARAGRAPH>', re.S)


def _clean(text):
    text = re.sub(r"<!\[CDATA\[|\]\]>", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_doc_xml(xml) -> str:
    """<DOC><SECTION><ARTICLE title><PARAGRAPH>… → 조항 제목과 문단을 줄 단위 평문으로"""
    if not xml:
        return ""
    lines = []
    for title, para in _TOKEN.findall(str(xml)):
        text = _clean(title or para)
        if text:
            lines.append(f"\n{text}" if title else text)
    return "\n".join(lines).strip() or _clean(str(xml))   # 형식이 다르면 태그만 제거


def build_mfds_docs(item_id, item_name, detail) -> list[dict]:
    docs = []
    for field, label, code in DOC_FIELDS:
        text = parse_doc_xml((detail or {}).get(field))
        if len(text) < 20:
            continue
        docs.append({
            "doc_id": f"mfds-{item_id}-{code}",
            "title": f"{item_name} — {label}",
            "url": NEDRUG_URL.format(item_id=item_id),
            "text": f"== {label} ==\n{text}",
            "query": label,
            "forced": False,
            "source_type": SOURCE_MFDS_DOC,
        })
    return docs
