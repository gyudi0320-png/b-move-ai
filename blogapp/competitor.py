"""상위 노출 경쟁 글 분석: 본문 길이, 사진 수, 소제목, 키워드 반복 횟수."""
from __future__ import annotations

import re
import statistics
import time
from dataclasses import dataclass, asdict, field
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from . import naver_api

UA = (
    "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
)
_NAVER_POST = re.compile(r"blog\.naver\.com/([A-Za-z0-9_\-]+)/(\d+)")


@dataclass
class PostAnalysis:
    rank: int
    title: str
    link: str
    blogger: str
    postdate: str
    description: str
    chars: int = 0
    images: int = 0
    headings: list[str] = field(default_factory=list)
    keyword_count: int = 0
    tags: list[str] = field(default_factory=list)
    excerpt: str = ""
    fetched: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def mobile_url(link: str) -> str:
    """blog.naver.com/{id}/{logNo} → 본문이 바로 들어있는 모바일 주소."""
    m = _NAVER_POST.search(link)
    if m:
        return f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}"
    return link


def parse_post_html(html_text: str, keyword: str) -> dict:
    soup = BeautifulSoup(html_text, "html.parser")
    body = (
        soup.select_one("div.se-main-container")  # 스마트에디터 ONE
        or soup.select_one("div#postViewArea")  # 구 에디터
        or soup.select_one("div#viewTypeSelector")
        or soup.find("article")
        or soup.body
        or soup
    )
    headings = [
        h.get_text(" ", strip=True)
        for h in body.select(".se-section-sectionTitle, .se-sectionTitle, h2, h3")
        if h.get_text(strip=True)
    ]
    img_sel = "img.se-image-resource, img.egjs-visible, .se-image img, .se-imageStrip img"
    images = body.select(img_sel) or body.find_all("img")
    text = re.sub(r"\s+", " ", body.get_text(" ", strip=True))
    tags = [t.get_text(strip=True).lstrip("#") for t in soup.select(".post_tag a, .tag_area a, a.item_tag")]
    kw = keyword.replace(" ", "")
    kw_count = text.replace(" ", "").count(kw) if kw else 0
    return {
        "chars": len(text.replace(" ", "")),
        "images": len(images),
        "headings": headings[:15],
        "keyword_count": kw_count,
        "tags": tags[:30],
        "excerpt": text[:1500],
    }


def fetch_post(link: str, keyword: str) -> dict | None:
    try:
        r = requests.get(mobile_url(link), headers={"User-Agent": UA}, timeout=10)
        if r.status_code != 200:
            return None
        r.encoding = r.apparent_encoding or "utf-8"
        return parse_post_html(r.text, keyword)
    except requests.RequestException:
        return None


def analyze_top_posts(keyword: str, n: int = 10, fetch_body: bool = True) -> list[PostAnalysis]:
    data = naver_api.blog_search(keyword, display=n, sort="sim")
    results = []
    for i, it in enumerate(data.get("items", []), start=1):
        pa = PostAnalysis(
            rank=i,
            title=it["title"],
            link=it["link"],
            blogger=it.get("bloggername", ""),
            postdate=it.get("postdate", ""),
            description=it["description"],
        )
        if fetch_body:
            parsed = fetch_post(it["link"], keyword)
            if parsed:
                for k, v in parsed.items():
                    setattr(pa, k, v)
                pa.fetched = True
            time.sleep(0.3)  # 상대 서버 배려
        results.append(pa)
    return results


def summarize(posts: list[PostAnalysis]) -> dict:
    got = [p for p in posts if p.fetched]
    if not got:
        return {"analyzed": 0}

    def med(vals):
        return int(statistics.median(vals)) if vals else 0

    tag_freq: dict[str, int] = {}
    for p in got:
        for t in p.tags:
            tag_freq[t] = tag_freq.get(t, 0) + 1
    hosts = {}
    for p in posts:
        h = urlparse(p.link).netloc
        hosts[h] = hosts.get(h, 0) + 1
    return {
        "analyzed": len(got),
        "median_chars": med([p.chars for p in got]),
        "median_images": med([p.images for p in got]),
        "median_keyword_count": med([p.keyword_count for p in got]),
        "median_headings": med([len(p.headings) for p in got]),
        "top_tags": sorted(tag_freq.items(), key=lambda x: -x[1])[:15],
        "hosts": hosts,
    }
