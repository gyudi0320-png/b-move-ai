"""Gemini로 키워드 아이디어, 경쟁 글 인사이트, 블로그 글, 이미지를 생성합니다."""
from __future__ import annotations

import json
import re

from . import config


class AIError(RuntimeError):
    pass


def _client():
    key = config.get("GEMINI_API_KEY")
    if not key:
        raise AIError("Gemini API 키가 없습니다. 관리자 설정에서 등록해 주세요.")
    from google import genai

    return genai.Client(api_key=key)


def parse_json(text: str):
    """모델이 ```json 코드블록으로 감싸서 줘도 파싱합니다."""
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise AIError("AI 응답을 해석하지 못했습니다. 다시 시도해 주세요.")
        end = max(t.rfind("}"), t.rfind("]"))
        return json.loads(t[start : end + 1])


def _generate_text(prompt: str, as_json: bool = False, temperature: float = 0.8) -> str:
    from google.genai import types

    cfg = types.GenerateContentConfig(
        temperature=temperature,
        response_mime_type="application/json" if as_json else "text/plain",
    )
    try:
        resp = _client().models.generate_content(
            model=config.get("GEMINI_TEXT_MODEL"), contents=prompt, config=cfg
        )
    except AIError:
        raise
    except Exception as e:  # 네트워크, 키 오류, 모델 이름 오류 등
        raise AIError(f"AI 호출 실패: {e}") from e
    return resp.text or ""


# ---------------- 키워드 ----------------
def suggest_keywords(seed: str, n: int = 20) -> list[dict]:
    """검색광고 API 키가 없을 때 쓰는 AI 키워드 아이디어 (검색량 없음)."""
    prompt = f"""너는 네이버 블로그 SEO 전문가야.
브랜드: {config.get('BRAND_PROFILE')}
시드 키워드: "{seed}"

네이버에서 실제로 사람들이 검색할 법한 롱테일 키워드 {n}개를 추천해줘.
지역명+서비스, 고민+해결, 비교/추천/후기형을 골고루 섞어.
JSON 배열로만 답해: [{{"keyword": "...", "intent": "정보|비교|구매|지역", "reason": "한 줄 이유"}}]"""
    data = parse_json(_generate_text(prompt, as_json=True))
    return data if isinstance(data, list) else data.get("keywords", [])


# ---------------- 경쟁 글 분석 ----------------
def competitor_insight(keyword: str, posts: list[dict], summary: dict) -> dict:
    lines = []
    for p in posts:
        lines.append(
            f"{p['rank']}위 | 제목: {p['title']} | 글자수 {p.get('chars', '?')} | 사진 {p.get('images', '?')} | "
            f"소제목: {', '.join(p.get('headings', [])[:6])} | 요약: {p.get('description', '')[:120]}"
        )
    prompt = f"""너는 네이버 블로그 상위노출 분석가야.
키워드 "{keyword}"로 검색했을 때 상위 노출된 글들이야.

{chr(10).join(lines)}

통계(중앙값): {json.dumps(summary, ensure_ascii=False)}
우리 브랜드: {config.get('BRAND_PROFILE')}

이 글들이 왜 노출되는지 분석하고, 우리가 이길 수 있는 글 기획을 제안해.
JSON으로만 답해:
{{
  "patterns": ["상위 글의 공통점 3~5개"],
  "gaps": ["경쟁 글들이 놓친 점, 우리가 차별화할 포인트 3개"],
  "recommended_titles": ["클릭을 부르는 제목 5개 (키워드 앞쪽 배치)"],
  "recommended_outline": ["소제목 5~7개"],
  "target_chars": 숫자,
  "target_images": 숫자
}}"""
    return parse_json(_generate_text(prompt, as_json=True, temperature=0.6))


# ---------------- 글 작성 ----------------
POST_SCHEMA_HINT = """{
  "title": "최종 제목",
  "title_candidates": ["대안 제목 4개"],
  "intro": "도입부 (공감 → 문제 제기, 3~5문장)",
  "sections": [
    {"heading": "소제목", "body": "본문. 문단은 빈 줄로 구분. 모바일에서 읽기 좋게 한 문단 2~3문장.",
     "image_prompt": "이 섹션에 어울리는 사진 묘사 (영어, 글자 없는 사진)", "image_alt": "사진 설명(한국어)"}
  ],
  "outro": "마무리와 행동 유도(상담/방문/댓글)",
  "hashtags": ["태그 10개, # 없이"],
  "thumbnail_prompt": "대표 이미지 묘사 (영어, 글자 없는 사진)"
}"""


def write_post(
    keyword: str,
    target: str,
    tone: str,
    length: int,
    insight: dict | None = None,
    extra: str = "",
) -> dict:
    insight_txt = json.dumps(insight, ensure_ascii=False) if insight else "없음"
    prompt = f"""너는 네이버 블로그 상위노출 글을 쓰는 전문 작가야.

[브랜드] {config.get('BRAND_PROFILE')}
[메인 키워드] {keyword}
[타겟 독자] {target}
[말투] {tone}
[목표 분량] 공백 제외 약 {length}자
[경쟁 글 분석] {insight_txt}
[추가 요청] {extra or '없음'}

작성 규칙:
- 메인 키워드를 제목 앞쪽에 넣고, 본문에 자연스럽게 5~8회 (억지 반복 금지)
- 소제목 5~7개, 섹션마다 사진 1장 (image_prompt)
- 직접 경험한 듯한 구체적 사례와 숫자를 넣되, 의학적 효과를 단정하거나 과장하지 말 것
- 경쟁 글이 놓친 차별화 포인트를 반드시 반영
- 마크다운 기호(**, ## 등) 쓰지 말고 순수 텍스트로

JSON으로만 답해. 형식:
{POST_SCHEMA_HINT}"""
    data = parse_json(_generate_text(prompt, as_json=True, temperature=0.85))
    return normalize_post(data)


def normalize_post(data: dict) -> dict:
    sections = []
    for s in data.get("sections", []) or []:
        sections.append(
            {
                "heading": str(s.get("heading", "")).strip(),
                "body": str(s.get("body", "")).strip(),
                "image_prompt": str(s.get("image_prompt", "")).strip(),
                "image_alt": str(s.get("image_alt", "")).strip(),
            }
        )
    tags = [str(t).lstrip("#").strip() for t in data.get("hashtags", []) or [] if str(t).strip()]
    return {
        "title": str(data.get("title", "")).strip(),
        "title_candidates": [str(t) for t in data.get("title_candidates", []) or []],
        "intro": str(data.get("intro", "")).strip(),
        "sections": sections,
        "outro": str(data.get("outro", "")).strip(),
        "hashtags": tags,
        "thumbnail_prompt": str(data.get("thumbnail_prompt", "")).strip(),
    }


# ---------------- 이미지 ----------------
def generate_image(prompt: str, style: str = "") -> bytes:
    """이미지 생성 모델로 PNG/JPEG 바이트를 받습니다."""
    from google.genai import types

    full = (
        f"{prompt}. {style}. High quality blog photo, natural lighting, Korean people if any, "
        "no text, no letters, no watermark, no logo."
    )
    try:
        resp = _client().models.generate_content(
            model=config.get("GEMINI_IMAGE_MODEL"),
            contents=full,
            config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
        )
    except Exception as e:
        raise AIError(f"이미지 생성 실패: {e}") from e
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                return part.inline_data.data
    raise AIError("이미지가 생성되지 않았습니다. 프롬프트를 바꿔 다시 시도해 주세요.")
