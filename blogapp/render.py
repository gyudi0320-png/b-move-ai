"""구조화된 글 → 블록 목록, HTML, 텍스트, 업로드용 ZIP."""
from __future__ import annotations

import base64
import html
import io
import json
import zipfile
from pathlib import Path

from .db import DATA_DIR

IMAGE_DIR = DATA_DIR / "images"
THUMB_SLOT = 0  # 대표 이미지. 섹션 i 이미지는 slot i+1


def image_path(post_id: int, slot: int) -> Path:
    return IMAGE_DIR / str(post_id) / f"slot_{slot:02d}.png"


def save_image(post_id: int, slot: int, data: bytes) -> str:
    p = image_path(post_id, slot)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def images_by_slot(images: list[dict]) -> dict[int, dict]:
    return {int(i["slot"]): i for i in images if Path(i.get("path", "")).exists()}


def blocks(content: dict, images: list[dict]) -> list[dict]:
    """에디터에 순서대로 넣을 블록: heading / text / image / tags."""
    by_slot = images_by_slot(images)
    out: list[dict] = []
    if THUMB_SLOT in by_slot:
        out.append({"type": "image", "path": by_slot[THUMB_SLOT]["path"], "alt": content.get("title", "")})
    if content.get("intro"):
        out.append({"type": "text", "text": content["intro"]})
    for i, s in enumerate(content.get("sections", []), start=1):
        if s.get("heading"):
            out.append({"type": "heading", "text": s["heading"]})
        if i in by_slot:
            out.append({"type": "image", "path": by_slot[i]["path"], "alt": s.get("image_alt", "")})
        if s.get("body"):
            out.append({"type": "text", "text": s["body"]})
    if content.get("outro"):
        out.append({"type": "text", "text": content["outro"]})
    if content.get("hashtags"):
        out.append({"type": "tags", "tags": content["hashtags"]})
    return out


def _para_html(text: str) -> str:
    parts = [p.strip() for p in text.split("\n\n") if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in parts)


def to_html(content: dict, images: list[dict], embed_images: bool = True) -> str:
    h = [f"<h1>{html.escape(content.get('title', ''))}</h1>"]
    for b in blocks(content, images):
        if b["type"] == "heading":
            h.append(f"<h2>{html.escape(b['text'])}</h2>")
        elif b["type"] == "text":
            h.append(_para_html(b["text"]))
        elif b["type"] == "image":
            if embed_images:
                data = base64.b64encode(Path(b["path"]).read_bytes()).decode()
                src = f"data:image/png;base64,{data}"
            else:
                src = f"images/{Path(b['path']).name}"
            h.append(f'<p><img src="{src}" alt="{html.escape(b["alt"])}" style="max-width:100%"></p>')
        elif b["type"] == "tags":
            h.append("<p>" + " ".join(f"#{html.escape(t)}" for t in b["tags"]) + "</p>")
    return "\n".join(h)


def to_text(content: dict) -> str:
    lines = [content.get("title", ""), ""]
    for b in blocks(content, []):
        if b["type"] == "heading":
            lines += ["", f"■ {b['text']}", ""]
        elif b["type"] == "text":
            lines += [b["text"], ""]
        elif b["type"] == "tags":
            lines += ["", " ".join(f"#{t}" for t in b["tags"])]
    return "\n".join(lines).strip() + "\n"


def char_count(content: dict) -> int:
    return len(to_text(content).replace(" ", "").replace("\n", ""))


def export_zip(post_id: int, content: dict, images: list[dict]) -> bytes:
    """로컬 업로더(tools/naver_upload.py)가 읽는 패키지: post.json + images/ + post.html + post.txt."""
    buf = io.BytesIO()
    blist = blocks(content, images)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        manifest_blocks = []
        for b in blist:
            if b["type"] == "image":
                name = f"images/{Path(b['path']).name}"
                z.write(b["path"], name)
                manifest_blocks.append({"type": "image", "file": name, "alt": b["alt"]})
            else:
                manifest_blocks.append(b)
        manifest = {
            "post_id": post_id,
            "title": content.get("title", ""),
            "tags": content.get("hashtags", []),
            "blocks": manifest_blocks,
        }
        z.writestr("post.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr("post.html", to_html(content, images, embed_images=False))
        z.writestr("post.txt", to_text(content))
    return buf.getvalue()
