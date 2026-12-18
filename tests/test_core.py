import base64
import hashlib
import hmac
import json
import zipfile
import io

import pytest


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setenv("BLOGAPP_DATA_DIR", str(tmp_path))
    import importlib
    from blogapp import db, render

    importlib.reload(db)
    importlib.reload(render)
    db.init_db()
    yield


def test_password_roundtrip():
    from blogapp import auth

    h = auth.hash_password("secret123")
    assert auth.verify_password("secret123", h)
    assert not auth.verify_password("wrong", h)
    assert not auth.verify_password("x", "garbage")


def test_authenticate_and_inactive():
    from blogapp import auth, db

    uid = db.create_user("kim", "김매니저", auth.hash_password("password1"), "admin")
    assert auth.authenticate("kim", "password1")["role"] == "admin"
    db.update_user(uid, active=0)
    assert auth.authenticate("kim", "password1") is None


def test_searchad_signature_matches_spec():
    from blogapp import naver_api

    sig = naver_api.searchad_signature("1700000000000", "GET", "/keywordstool", "sk")
    expected = base64.b64encode(
        hmac.new(b"sk", b"1700000000000.GET./keywordstool", hashlib.sha256).digest()
    ).decode()
    assert sig == expected


def test_parse_keywordstool_handles_lt10():
    from blogapp import naver_api

    stats = naver_api.parse_keywordstool(
        {"keywordList": [
            {"relKeyword": "울산헬스장", "monthlyPcQcCnt": 1200, "monthlyMobileQcCnt": "8,300", "compIdx": "높음"},
            {"relKeyword": "희귀키워드", "monthlyPcQcCnt": "< 10", "monthlyMobileQcCnt": "< 10", "compIdx": "낮음"},
        ]}
    )
    assert stats[0].total == 9500
    assert stats[1].total == 10


def test_grade():
    from blogapp.naver_api import KeywordStat, grade

    s = KeywordStat("a", 500, 500, 1000, "중간", docs=500, ratio=0.5)
    assert "황금" in grade(s)
    s.ratio = 30
    assert grade(s) == "레드오션"
    assert grade(KeywordStat("b", 10, 10, 20, "")) == "검색 적음"


def test_enrich_with_docs(monkeypatch):
    from blogapp import naver_api
    from blogapp.naver_api import KeywordStat

    monkeypatch.setattr(naver_api, "blog_doc_count", lambda q: {"a": 300, "b": 90000}[q])
    stats = [KeywordStat("b", 0, 1000, 1000, ""), KeywordStat("a", 0, 2000, 2000, "")]
    out = naver_api.enrich_with_docs(stats, top_n=5, pause=0)
    assert [s.keyword for s in out] == ["a", "b"]
    assert out[0].ratio == 0.15 and "황금" in out[0].grade
    assert out[1].grade == "레드오션"


def test_clean_strips_tags():
    from blogapp.naver_api import clean

    assert clean("<b>울산</b> 헬스장 &amp; PT") == "울산 헬스장 & PT"


def test_parse_post_html_smarteditor():
    from blogapp import competitor

    html = """<html><body><div class="se-main-container">
      <div class="se-section-sectionTitle">라운드숄더 원인</div>
      <p>라운드숄더 교정은 꾸준함이 중요합니다. 라운드숄더</p>
      <div class="se-image"><img class="se-image-resource" src="a.jpg"></div>
      <img class="se-image-resource" src="b.jpg">
    </div><div class="post_tag"><a>#체형교정</a><a>#울산PT</a></div></body></html>"""
    r = competitor.parse_post_html(html, "라운드 숄더")
    assert r["images"] == 2
    assert r["headings"] == ["라운드숄더 원인"]
    assert r["keyword_count"] == 3
    assert r["tags"] == ["체형교정", "울산PT"]


def test_mobile_url():
    from blogapp.competitor import mobile_url

    assert mobile_url("https://blog.naver.com/abc_1/223456789") == "https://m.blog.naver.com/abc_1/223456789"
    assert mobile_url("https://x.tistory.com/1") == "https://x.tistory.com/1"


def test_summarize():
    from blogapp.competitor import PostAnalysis, summarize

    posts = [
        PostAnalysis(1, "t", "https://blog.naver.com/a/1", "", "", "", chars=1000, images=5, fetched=True, tags=["x"]),
        PostAnalysis(2, "t", "https://blog.naver.com/b/2", "", "", "", chars=3000, images=9, fetched=True, tags=["x", "y"]),
        PostAnalysis(3, "t", "https://blog.naver.com/c/3", "", "", ""),
    ]
    s = summarize(posts)
    assert s["analyzed"] == 2 and s["median_chars"] == 2000 and s["top_tags"][0] == ("x", 2)


def test_parse_json_variants():
    from blogapp.ai import parse_json

    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('설명 {"a": [1,2]} 끝') == {"a": [1, 2]}


SAMPLE = {
    "title": "울산 라운드숄더 교정 가이드",
    "title_candidates": [],
    "intro": "어깨가 말려 고민이신가요?",
    "sections": [
        {"heading": "원인", "body": "첫 문단\n\n둘째 문단", "image_prompt": "posture", "image_alt": "자세"},
        {"heading": "운동", "body": "운동 방법", "image_prompt": "", "image_alt": ""},
    ],
    "outro": "상담 문의 주세요.",
    "hashtags": ["울산PT", "체형교정"],
    "thumbnail_prompt": "gym",
}


def test_blocks_html_text_zip():
    from blogapp import ai, render, workflow

    content = ai.normalize_post(SAMPLE)
    assert [s[0] for s in workflow.image_slots(content)] == [0, 1]

    p0 = render.save_image(7, 0, b"\x89PNGthumb")
    p1 = render.save_image(7, 1, b"\x89PNGsec1")
    images = [{"slot": 0, "path": p0}, {"slot": 1, "path": p1}]
    types = [b["type"] for b in render.blocks(content, images)]
    assert types == ["image", "text", "heading", "image", "text", "heading", "text", "text", "tags"]

    html = render.to_html(content, images)
    assert "<h2>원인</h2>" in html and "data:image/png;base64" in html
    assert "<p>첫 문단</p><p>둘째 문단</p>" in html
    text = render.to_text(content)
    assert "■ 원인" in text and "#울산PT #체형교정" in text

    z = zipfile.ZipFile(io.BytesIO(render.export_zip(7, content, images)))
    manifest = json.loads(z.read("post.json"))
    assert manifest["title"] == content["title"]
    img_files = [b["file"] for b in manifest["blocks"] if b["type"] == "image"]
    assert img_files == ["images/slot_00.png", "images/slot_01.png"]
    assert all(f in z.namelist() for f in img_files)


def test_post_crud_and_image_workflow(monkeypatch):
    from blogapp import ai, auth, db, workflow

    uid = db.create_user("lee", "이코치", auth.hash_password("password1"))
    content = ai.normalize_post(SAMPLE)
    pid = db.create_post(uid, "라운드숄더", content["title"], content)
    monkeypatch.setattr(ai, "generate_image", lambda prompt, style="": b"img:" + prompt.encode())

    _, c, imgs = workflow.load_post(pid)
    for slot, prompt, _ in workflow.image_slots(c):
        imgs = workflow.generate_image_for_slot(pid, slot, prompt, "", imgs)
    imgs = workflow.set_uploaded_image(pid, 1, b"mine", imgs)
    row, _, imgs = workflow.load_post(pid)
    assert [i["slot"] for i in imgs] == [0, 1]
    assert imgs[1]["prompt"] == "(직접 업로드)"

    db.update_post(pid, status="ready")
    assert len(db.list_posts(status="ready")) == 1
    assert len(db.list_posts(user_id=uid + 99)) == 0
    db.delete_post(pid)
    assert db.get_post(pid) is None


def test_config_priority(monkeypatch):
    from blogapp import config, db

    assert config.get("GEMINI_TEXT_MODEL") == "gemini-2.5-flash"
    db.set_setting("GEMINI_TEXT_MODEL", "from-db")
    assert config.get("GEMINI_TEXT_MODEL") == "from-db"
    monkeypatch.setenv("GEMINI_TEXT_MODEL", "from-env")
    assert config.get("GEMINI_TEXT_MODEL") == "from-env"
    assert config.source("GEMINI_TEXT_MODEL") == "환경변수"


def test_uploader_rejects_zip_slip(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("up", "tools/naver_upload.py")
    up = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(up)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
        z.writestr("post.json", "{}")
    with pytest.raises(ValueError):
        up.load_package(bad)
