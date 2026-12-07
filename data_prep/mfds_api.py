"""
식약처 공공데이터 API 호출 (e약은요, 의약품 제품 허가정보)
- 재시도, 호출 간격
- 인증키는 .env에서
"""
import re
import time
from urllib.parse import unquote

import requests

from settings import get_secret

EASY_URL = "https://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList"
DTL_URL = "https://apis.data.go.kr/1471000/DrugPrdtPrmsnInfoService08/getDrugPrdtPrmsnDtlInq08"
PAGE_SIZE = 100   # 한 번에 받을 수 있는 최대 건수


class ApiError(Exception):
    pass


def _service_key():
    key = get_secret("DATA_GO_KR_KEY")
    return unquote(key) if "%" in key else key   # 인코딩 키면 디코딩 (이중 인코딩 방지)


def _mask(text) -> str:
    """에러 메시지 속 인증키 가리기 (requests는 실패한 URL을 메시지에 그대로 넣는다)"""
    return re.sub(r"(serviceKey=)[^&\s'\"]+", r"\1****", str(text))


def call(url, max_retries=3, **params):
    """→ (items, totalCount). 재시도 후에도 실패하면 ApiError"""
    params = {"serviceKey": _service_key(), "type": "json", "pageNo": 1, "numOfRows": 10, **params}
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            try:
                data = r.json()
            except ValueError:
                raise ApiError(f"JSON이 아닌 응답: {r.text[:200]}")
            root = data.get("response", data)
            header, body = root.get("header", {}), root.get("body", {})
            if header.get("resultCode") not in ("00", None):
                raise ApiError(f"{header.get('resultCode')} {header.get('resultMsg')}")
            items = body.get("items") or []
            if isinstance(items, dict):
                items = items.get("item", [])
            if isinstance(items, dict):
                items = [items]
            return items, int(body.get("totalCount") or 0)
        except (requests.RequestException, ApiError) as e:
            last_err = e
            if attempt < max_retries:
                time.sleep(1.5 * attempt)   # 점점 길게 기다렸다 재시도
    raise ApiError(f"API 호출 실패 ({max_retries}회): {_mask(last_err)}")


def fetch_easy_page(page, max_retries=3):
    """e약은요 한 페이지 → (items, totalCount)"""
    return call(EASY_URL, max_retries=max_retries, pageNo=page, numOfRows=PAGE_SIZE)


def fetch_detail(item_seq, max_retries=3):
    """
    허가정보 상세 1건. 응답의 ITEM_SEQ가 요청과 같을 때만 반환 (파라미터 무시 방지)
    없으면 None
    """
    items, _ = call(DTL_URL, max_retries=max_retries, item_seq=item_seq, numOfRows=1)
    if items and str(items[0].get("ITEM_SEQ")) == str(item_seq):
        return items[0]
    return None