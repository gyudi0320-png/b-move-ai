"""여러 화면에서 함께 쓰는 작업 단위."""
from __future__ import annotations

import json

from . import ai, db, render


def load_post(post_id: int):
    row = db.get_post(post_id)
    if not row:
        return None, None, None
    return row, json.loads(row["content_json"]), json.loads(row["images_json"] or "[]")


def image_slots(content: dict) -> list[tuple[int, str, str]]:
    """(slot, prompt, 설명) 목록. slot 0 = 대표 이미지."""
    slots = [(render.THUMB_SLOT, content.get("thumbnail_prompt", ""), "대표 이미지")]
    for i, s in enumerate(content.get("sections", []), start=1):
        slots.append((i, s.get("image_prompt", ""), s.get("heading", f"섹션 {i}")))
    return [s for s in slots if s[1]]


def generate_image_for_slot(post_id: int, slot: int, prompt: str, style: str, images: list[dict]) -> list[dict]:
    data = ai.generate_image(prompt, style)
    path = render.save_image(post_id, slot, data)
    images = [i for i in images if int(i["slot"]) != slot]
    images.append({"slot": slot, "path": path, "prompt": prompt})
    images.sort(key=lambda i: int(i["slot"]))
    db.update_post(post_id, images_json=json.dumps(images, ensure_ascii=False))
    return images


def set_uploaded_image(post_id: int, slot: int, data: bytes, images: list[dict]) -> list[dict]:
    path = render.save_image(post_id, slot, data)
    images = [i for i in images if int(i["slot"]) != slot]
    images.append({"slot": slot, "path": path, "prompt": "(직접 업로드)"})
    images.sort(key=lambda i: int(i["slot"]))
    db.update_post(post_id, images_json=json.dumps(images, ensure_ascii=False))
    return images
