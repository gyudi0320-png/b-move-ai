"""네이버 블로그 반자동 업로더 (실험 기능) — 내 PC에서 실행합니다.

앱의 '업로드 패키지(ZIP)'를 받아 브라우저를 열고, 제목·본문·사진을 스마트에디터에 넣은 뒤
기본적으로 **임시저장**까지만 합니다. 내용 확인 후 발행은 직접 누르세요.

준비 (최초 1회):
    pip install playwright
    playwright install chromium

실행:
    python tools/naver_upload.py post_12.zip --blog-id myblogid
    python tools/naver_upload.py post_12.zip --blog-id myblogid --publish   # 발행까지 시도

로그인:
    비밀번호는 이 프로그램에 저장하지 않습니다. 처음 실행하면 열린 브라우저에서 직접 로그인하세요.
    로그인 상태는 ~/.bmove_naver_profile 폴더에 남아 다음부터는 바로 진행됩니다.

주의:
    네이버 에디터 화면이 바뀌면 SELECTORS를 고쳐야 할 수 있습니다.
    자동 입력이 실패하면 브라우저를 그대로 둔 채 안내가 나오니, 남은 부분을 직접 마무리하면 됩니다.
    짧은 시간에 많은 글을 자동으로 올리면 계정이 제한될 수 있으니 사람이 확인하며 한 편씩 올리세요.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import zipfile
from pathlib import Path

PROFILE_DIR = Path.home() / ".bmove_naver_profile"
LOGIN_URL = "https://nid.naver.com/nidlogin.login"
WRITE_URL = "https://blog.naver.com/{blog_id}?Redirect=Write&"

# 네이버 스마트에디터 ONE 셀렉터 (화면 개편 시 여기만 고치면 됩니다)
SELECTORS = {
    "popup_cancel": "button.se-popup-button-cancel",  # '작성 중인 글이 있습니다' → 취소
    "help_close": "button.se-help-panel-close-button",
    "title": ".se-documentTitle .se-text-paragraph",
    "body_paragraph": ".se-component.se-text .se-text-paragraph",
    "image_button": "button.se-image-toolbar-button",
    "bold_key": "Control+b",
}


def log(msg: str) -> None:
    print(f"[업로더] {msg}", flush=True)


def wait_user(msg: str) -> None:
    input(f"\n👉 {msg}\n   완료되면 Enter를 누르세요... ")


def load_package(zip_path: Path) -> tuple[dict, Path]:
    tmp = Path(tempfile.mkdtemp(prefix="bmove_post_"))
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            target = (tmp / name).resolve()
            if not str(target).startswith(str(tmp.resolve())):
                raise ValueError(f"잘못된 파일 경로: {name}")
        z.extractall(tmp)
    return json.loads((tmp / "post.json").read_text(encoding="utf-8")), tmp


def ensure_login(page) -> None:
    page.goto("https://blog.naver.com/")
    if _logged_in(page):
        return
    page.goto(LOGIN_URL)
    wait_user("열린 브라우저에서 네이버에 로그인해 주세요. (2단계 인증 포함)")
    if not _logged_in(page):
        raise SystemExit("로그인이 확인되지 않았습니다. 다시 실행해 주세요.")


def _logged_in(page) -> bool:
    cookies = page.context.cookies("https://naver.com")
    return any(c["name"] == "NID_AUT" for c in cookies)


def editor_frame(page):
    page.wait_for_timeout(3000)
    for f in page.frames:
        if f.name == "mainFrame":
            return f
    return page.main_frame


def dismiss_popups(frame) -> None:
    for key in ("popup_cancel", "help_close"):
        loc = frame.locator(SELECTORS[key])
        if loc.count():
            try:
                loc.first.click(timeout=2000)
            except Exception:
                pass


def type_text(page, text: str) -> None:
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line:
            page.keyboard.insert_text(line)
        if i < len(lines) - 1:
            page.keyboard.press("Enter")
    page.keyboard.press("Enter")


def focus_end(frame, page) -> None:
    frame.locator(SELECTORS["body_paragraph"]).last.click()
    page.keyboard.press("Control+End")


def insert_image(frame, page, path: Path) -> None:
    with page.expect_file_chooser(timeout=10000) as fc:
        frame.locator(SELECTORS["image_button"]).first.click()
    fc.value.set_files(str(path))
    page.wait_for_timeout(3500)  # 업로드 대기
    focus_end(frame, page)


def fill_post(page, frame, post: dict, base: Path) -> None:
    frame.locator(SELECTORS["title"]).first.click()
    page.keyboard.insert_text(post["title"])
    log("제목 입력 완료")

    frame.locator(SELECTORS["body_paragraph"]).first.click()
    for i, b in enumerate(post["blocks"], 1):
        if b["type"] == "heading":
            page.keyboard.press(SELECTORS["bold_key"])
            page.keyboard.insert_text(b["text"])
            page.keyboard.press(SELECTORS["bold_key"])
            page.keyboard.press("Enter")
        elif b["type"] == "text":
            type_text(page, b["text"])
        elif b["type"] == "image":
            insert_image(frame, page, base / b["file"])
        elif b["type"] == "tags":
            pass  # 태그는 발행 단계에서 입력
        log(f"본문 {i}/{len(post['blocks'])} ({b['type']})")
        time.sleep(0.3)


def save_draft(frame) -> None:
    frame.get_by_role("button", name="저장").first.click()


def publish(frame, page, tags: list[str]) -> None:
    frame.get_by_role("button", name="발행").first.click()
    page.wait_for_timeout(1500)
    tag_input = frame.locator("input[placeholder*='태그']")
    if tag_input.count():
        for t in tags[:30]:
            tag_input.first.fill(t)
            page.keyboard.press("Enter")
    wait_user("발행 설정(카테고리, 공개 범위, 태그)을 확인한 뒤 '발행'을 직접 눌러 주세요.")


def main() -> int:
    ap = argparse.ArgumentParser(description="네이버 블로그 반자동 업로더")
    ap.add_argument("zip", type=Path, help="앱에서 받은 post_N.zip")
    ap.add_argument("--blog-id", required=True, help="네이버 블로그 아이디 (blog.naver.com/아이디)")
    ap.add_argument("--publish", action="store_true", help="임시저장 대신 발행 화면까지 진행")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright가 필요합니다:  pip install playwright && playwright install chromium")
        return 1

    post, base = load_package(args.zip)
    log(f"‘{post['title']}’ 블록 {len(post['blocks'])}개")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, viewport={"width": 1280, "height": 900}, locale="ko-KR"
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ensure_login(page)
        page.goto(WRITE_URL.format(blog_id=args.blog_id))
        frame = editor_frame(page)
        dismiss_popups(frame)
        try:
            fill_post(page, frame, post, base)
        except Exception as e:
            log(f"자동 입력 중 멈춤: {e}")
            wait_user("남은 내용은 브라우저에서 직접 입력해 주세요. (post.txt, images 폴더: " + str(base) + ")")
        if args.publish:
            publish(frame, page, post.get("tags", []))
        else:
            try:
                save_draft(frame)
                log("임시저장 완료. 네이버 에디터에서 확인 후 발행하세요.")
            except Exception:
                wait_user("'저장' 버튼을 직접 눌러 임시저장해 주세요.")
            if post.get("tags"):
                log("발행할 때 넣을 태그: " + " ".join("#" + t for t in post["tags"]))
        wait_user("브라우저를 닫아도 되면")
        ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
