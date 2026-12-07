"""
항목 텍스트 구성
설계 문서: docs/02_항목텍스트.md

e약은요 + 허가정보 상세에서 가져온 값을 받아
의약품 1건을 하나의 검색 텍스트로 만든다.
도메인에 묶인 규칙(필드, 분류 키워드, 성분명 정규화)은 이 파일에 모은다.
"""
import re

# ── 항목 텍스트에 넣을 필드 (라벨, 키) — 순서대로 출력 ──
FIELDS = [
    ("제품명", "itemName"),
    ("업체명", "entpName"),
    ("주성분", "ingredients"),          # 정규화된 한글 주성분 리스트
    ("주성분(영문)", "ingredients_eng"),
    ("분류", "category"),
    ("효능", "efcyQesitm"),
    ("사용법", "useMethodQesitm"),
    ("경고", "atpnWarnQesitm"),
    ("주의사항", "atpnQesitm"),
    ("상호작용", "intrcQesitm"),
    ("부작용", "seQesitm"),
    ("보관법", "depositMethodQesitm"),
]

# ── 분류 키워드 (효능 텍스트 기준) ──
CATEGORY_KEYWORDS = {
    "해열·진통": ["발열", "해열", "두통", "치통", "생리통", "월경통", "근육통", "신경통", "관절통"],
    "감기": ["감기", "콧물", "코막힘", "기침", "가래"],
    "소화·위장": ["소화불량", "속쓰림", "위산", "제산", "설사", "변비", "위장"],
    "알레르기": ["알레르기", "비염", "두드러기", "가려움"],
    "피부·외용": ["상처", "무좀", "습진", "벌레", "화상", "피부염", "피부"],
}
# 제품명에 이 말이 있으면 효능 키워드와 관계없이 피부·외용 (크림이 '가려움' 때문에 알레르기로 가는 문제)
TOPICAL_NAME_PATTERN = r"크림|연고|로션|외용"
DEFAULT_CATEGORY = "기타"

# ── 주성분 정규화: 확실한 표기만 규칙으로 제거 (애매한 건 프롬프트 1에 맡김) ──
_REMOVE_PATTERNS = [
    r"\[M\d+\]",            # 성분 코드  [M279100]
    r"\d+(\.\d+)?\s*%",     # 아스코르브산과립97%
    r"\d+\s*배산",           # 시아노코발라민100배산
    r"과립",
    r"미분화",
    r"무수물",              # 카페인무수물
]


def clean_text(value) -> str:
    """None → '', 연속 공백·줄바꿈 → 공백 하나"""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_ingredient(name: str) -> str:
    """'아스코르브산과립97%' → '아스코르브산'"""
    s = name
    for pattern in _REMOVE_PATTERNS:
        s = re.sub(pattern, "", s)
    return s.strip()


def parse_ingredients(raw) -> tuple[list[str], list[str]]:
    """
    허가정보 MAIN_ITEM_INGR → (원본 성분명 리스트, 정규화 성분명 리스트)
    '[M279100]아세트아미노펜과립|[M...]카페인무수물'
      → (['아세트아미노펜과립', '카페인무수물'], ['아세트아미노펜', '카페인'])
    순서는 유지하고 중복은 제거한다. (보화소합원의 대환·소환 중복 대응)
    """
    if not raw:
        return [], []
    originals = [re.sub(r"\[M\d+\]", "", x).strip() for x in str(raw).split("|")]
    originals = list(dict.fromkeys(o for o in originals if o))
    normalized = list(dict.fromkeys(n for n in map(normalize_ingredient, originals) if n))
    return originals, normalized


def parse_ingredients_eng(raw) -> list[str]:
    """'Acetaminophen/Pamabrom' → ['Acetaminophen', 'Pamabrom']"""
    if not raw:
        return []
    return list(dict.fromkeys(x.strip() for x in str(raw).split("/") if x.strip()))


def classify(efcy_text: str, item_name: str = "") -> str:
    """
    효능 텍스트로 분류를 정한다.
    - 제품명이 크림·연고·로션이면 피부·외용
    - 그 밖에는 키워드가 가장 많이 걸린 분류, 동점이면 효능 텍스트에서 먼저 나온 분류
    """
    if re.search(TOPICAL_NAME_PATTERN, item_name or ""):
        return "피부·외용"
    text = clean_text(efcy_text)
    best, best_key = DEFAULT_CATEGORY, (0, 0)
    for category, keywords in CATEGORY_KEYWORDS.items():
        positions = [text.find(k) for k in keywords if k in text]
        if not positions:
            continue
        key = (len(positions), -min(positions))   # (많이 걸림, 먼저 나옴)
        if key > best_key:
            best, best_key = category, key
    return best


def build_item_text(item: dict) -> str:
    """
    의약품 1건 → 검색 텍스트
    값이 비어 있는 필드는 줄 자체를 생략한다.
    """
    lines = []
    for label, key in FIELDS:
        value = item.get(key)
        if isinstance(value, list):
            value = ", ".join(value)
        value = clean_text(value)
        if value:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


if __name__ == "__main__":
    # 동작 확인용 (노트북에서 확인한 어린이타이레놀산 데이터 일부)
    raw_easy = {
        "itemSeq": "202005623",
        "itemName": "어린이타이레놀산160밀리그램(아세트아미노펜)",
        "entpName": "켄뷰코리아판매유한회사",
        "efcyQesitm": "이 약은 감기로 인한 발열 및 동통(통증), 두통, 신경통, 근육통, 월경통, 염좌통(삔 통증), 치통, 관절통, 류마티양 동통(통증)에 사용합니다.\n\n",
        "useMethodQesitm": "만 7~12세 소아는 1회 권장용량을 4~6시간마다 필요시 물 없이 혀에 직접 복용합니다.\n\n",
        "atpnWarnQesitm": None,
        "depositMethodQesitm": "실온에서 보관하십시오.\n\n어린이의 손이 닿지 않는 곳에 보관하십시오.",
    }
    raw_dtl = {
        "MAIN_ITEM_INGR": "[M279100]아세트아미노펜과립",
        "MAIN_INGR_ENG": "Acetaminophen Granules",
    }

    originals, normalized = parse_ingredients(raw_dtl["MAIN_ITEM_INGR"])
    item = {
        **raw_easy,
        "ingredients": normalized,
        "ingredients_eng": parse_ingredients_eng(raw_dtl["MAIN_INGR_ENG"]),
        "category": classify(raw_easy["efcyQesitm"]),
    }
    print(build_item_text(item))

    print("\n── 정규화 확인 ──")
    for raw in ["[M1]아스코르브산과립97%", "[M2]시아노코발라민100배산", "[M3]카페인무수물",
                "[M4]갈근|[M4]갈근|[M5]감초", "[M6]클로르페니라민말레산염"]:
        print(f"{raw:35s} → {parse_ingredients(raw)[1]}")
