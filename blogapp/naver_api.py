"""네이버 공식 API.

- 검색광고 API(keywordstool): 연관 키워드와 월간 검색량(PC/모바일), 광고 경쟁도
- 검색 API(blog.json): 키워드별 블로그 문서 수, 상위 노출 글 목록
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import re
import time
from dataclasses import dataclass, asdict

import requests

from . import config

SEARCHAD_BASE = "https://api.searchad.naver.com"
OPENAPI_BASE = "https://openapi.naver.com"
TIMEOUT = 15


class NaverAPIError(RuntimeError):
    pass


# ---------------- 검색광고 API ----------------
def searchad_signature(timestamp: str, method: str, uri: str, secret_key: str) -> str:
    message = f"{timestamp}.{method}.{uri}"
    digest = hmac.new(secret_key.encode(), message.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def _searchad_headers(method: str, uri: str) -> dict:
    ts = str(int(time.time() * 1000))
    return {
        "Content-Type": "application/json; charset=UTF-8",
        "X-Timestamp": ts,
        "X-API-KEY": config.get("NAVER_AD_API_KEY"),
        "X-Customer": str(config.get("NAVER_AD_CUSTOMER_ID")),
        "X-Signature": searchad_signature(ts, method, uri, config.get("NAVER_AD_SECRET_KEY")),
    }


def _to_int(v) -> int:
    """검색광고 API는 10 미만을 '< 10' 문자열로 줍니다."""
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).replace(",", "").strip()
    if s.startswith("<"):
        return 5
    try:
        return int(float(s))
    except ValueError:
        return 0


@dataclass
class KeywordStat:
    keyword: str
    pc: int
    mobile: int
    total: int
    comp_idx: str  # 광고 경쟁도: 높음/중간/낮음
    docs: int | None = None  # 블로그 문서 수
    ratio: float | None = None  # 문서 수 / 검색량 (낮을수록 블루오션)
    grade: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def parse_keywordstool(payload: dict) -> list[KeywordStat]:
    out = []
    for item in payload.get("keywordList", []):
        pc = _to_int(item.get("monthlyPcQcCnt", 0))
        mo = _to_int(item.get("monthlyMobileQcCnt", 0))
        out.append(KeywordStat(item.get("relKeyword", ""), pc, mo, pc + mo, item.get("compIdx", "")))
    return out


def related_keywords(seeds: list[str]) -> list[KeywordStat]:
    if not config.has("NAVER_AD_API_KEY", "NAVER_AD_SECRET_KEY", "NAVER_AD_CUSTOMER_ID"):
        raise NaverAPIError("검색광고 API 키가 없습니다. 관리자 설정에서 등록해 주세요.")
    hints = [s.replace(" ", "") for s in seeds if s.strip()][:5]
    uri = "/keywordstool"
    r = requests.get(
        SEARCHAD_BASE + uri,
        params={"hintKeywords": ",".join(hints), "showDetail": "1"},
        headers=_searchad_headers("GET", uri),
        timeout=TIMEOUT,
    )
    if r.status_code != 200:
        raise NaverAPIError(f"검색광고 API 오류 {r.status_code}: {r.text[:200]}")
    return parse_keywordstool(r.json())


# ---------------- 검색 API (블로그) ----------------
_TAG = re.compile(r"<[^>]+>")


def clean(text: str) -> str:
    return html.unescape(_TAG.sub("", text or "")).strip()


def blog_search(query: str, display: int = 10, sort: str = "sim") -> dict:
    if not config.has("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"):
        raise NaverAPIError("네이버 검색 API 키가 없습니다. 관리자 설정에서 등록해 주세요.")
    r = requests.get(
        OPENAPI_BASE + "/v1/search/blog.json",
        params={"query": query, "display": display, "sort": sort},
        headers={
            "X-Naver-Client-Id": config.get("NAVER_CLIENT_ID"),
            "X-Naver-Client-Secret": config.get("NAVER_CLIENT_SECRET"),
        },
        timeout=TIMEOUT,
    )
    if r.status_code != 200:
        raise NaverAPIError(f"검색 API 오류 {r.status_code}: {r.text[:200]}")
    data = r.json()
    for it in data.get("items", []):
        it["title"] = clean(it.get("title"))
        it["description"] = clean(it.get("description"))
    return data


def blog_doc_count(query: str) -> int:
    return int(blog_search(query, display=1).get("total", 0))


# ---------------- 키워드 평가 ----------------
def grade(stat: KeywordStat) -> str:
    if stat.total < 100:
        return "검색 적음"
    if stat.ratio is None:
        return ""
    if stat.ratio < 1:
        return "🥇 황금"
    if stat.ratio < 5:
        return "🥈 추천"
    if stat.ratio < 20:
        return "보통"
    return "레드오션"


def enrich_with_docs(stats: list[KeywordStat], top_n: int = 20, pause: float = 0.12) -> list[KeywordStat]:
    """검색량 상위 top_n 키워드에 블로그 문서 수와 등급을 붙입니다 (검색 API 일 25,000회 한도)."""
    stats = sorted(stats, key=lambda s: s.total, reverse=True)
    for s in stats[:top_n]:
        try:
            s.docs = blog_doc_count(s.keyword)
            s.ratio = round(s.docs / max(s.total, 1), 2)
        except NaverAPIError:
            s.docs = None
        s.grade = grade(s)
        time.sleep(pause)
    for s in stats[top_n:]:
        s.grade = grade(s)
    return stats
