"""
한국어 위키백과 API (MediaWiki)
- User-Agent에 연락처 포함, 호출 간격, 재시도
- 출처와 이용 조건: CC BY-SA 4.0, 원문 URL을 함께 저장
"""
import re
import time

import requests

from settings import get_secret, load_settings

API_URL = "https://ko.wikipedia.org/w/api.php"
TAIL_SECTIONS = ["각주", "같이 보기", "외부 링크", "참고 문헌", "참고 자료", "내용주"]

_last_call = 0.0


class WikiError(Exception):
    pass


def _get(params, cfg=None):
    global _last_call
    cfg = cfg or load_settings()
    interval = cfg["collect"]["request_interval_sec"]
    retries = cfg["collect"]["max_retries"]
    headers = {"User-Agent": get_secret("WIKI_USER_AGENT")}
    params = {"format": "json", "formatversion": "2", **params}

    last_err = None
    for attempt in range(1, retries + 1):
        wait = interval - (time.time() - _last_call)   # 직전 호출과 간격 유지
        if wait > 0:
            time.sleep(wait)
        try:
            r = requests.get(API_URL, params=params, headers=headers, timeout=15)
            _last_call = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                raise WikiError(f"HTTP {r.status_code}")
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise WikiError(data["error"].get("code", "unknown"))
            return data
        except (requests.RequestException, ValueError, WikiError) as e:
            last_err = e
            if attempt < retries:
                time.sleep(interval * 2 ** attempt)   # 점점 길게 기다림
    raise WikiError(f"위키백과 호출 실패: {type(last_err).__name__} {last_err}")


def search(query, limit=5, cfg=None):
    """검색 → [{"pageid", "title", "snippet", "redirect"}]  (본문 없음)"""
    data = _get({
        "action": "query", "list": "search", "srsearch": query,
        "srlimit": limit, "srnamespace": 0, "srprop": "snippet|redirecttitle",
    }, cfg)
    return [{
        "pageid": h["pageid"],
        "title": h["title"],
        "snippet": h.get("snippet", ""),
        "redirect": h.get("redirecttitle"),
    } for h in data.get("query", {}).get("search", [])]


def lookup_title(title, cfg=None):
    """
    제목으로 문서를 바로 찾기 (리다이렉트 따라감). 없거나 동음이의어 문서면 None
    주성분 문서가 검색 순위에서 밀려도 빠지지 않게 하기 위해 쓴다
    """
    data = _get({
        "action": "query", "titles": title, "redirects": 1,
        "prop": "info|pageprops", "ppprop": "disambiguation",
    }, cfg)
    pages = data.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or "disambiguation" in pages[0].get("pageprops", {}):
        return None
    page = pages[0]
    return {
        "pageid": page["pageid"],
        "title": page["title"],
        "snippet": "",
        "redirect": title if page["title"] != title else None,
    }


def fetch_page(pageid, cfg=None):
    """본문(평문)과 원문 URL"""
    data = _get({
        "action": "query", "pageids": pageid,
        "prop": "extracts|info", "explaintext": 1, "inprop": "url",
    }, cfg)
    page = data["query"]["pages"][0]
    return {
        "pageid": page["pageid"],
        "title": page["title"],
        "url": page.get("fullurl", f"https://ko.wikipedia.org/?curid={page['pageid']}"),
        "text": clean_extract(page.get("extract", "")),
    }


def clean_extract(text):
    """각주·같이 보기 같은 끝부분 절을 잘라내고, 빈 줄을 정리"""
    for name in TAIL_SECTIONS:
        m = re.search(rf"\n=+\s*{re.escape(name)}\s*=+", text)
        if m:
            text = text[:m.start()]
    return re.sub(r"\n{3,}", "\n\n", text).strip()
