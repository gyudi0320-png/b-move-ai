"""API 키와 모델 설정.

우선순위: 환경변수 > .streamlit/secrets.toml > 관리자 화면에서 저장한 값(DB).
팀원은 키를 몰라도 되고, 관리자 한 명만 등록하면 모두가 씁니다.
"""
from __future__ import annotations

import os

from . import db

# key -> (설명, 기본값, 비밀값 여부)
SETTINGS = {
    "GEMINI_API_KEY": ("Google Gemini API 키 (글/이미지 생성)", "", True),
    "GEMINI_TEXT_MODEL": ("글쓰기 모델", "gemini-2.5-flash", False),
    "GEMINI_IMAGE_MODEL": ("이미지 생성 모델", "gemini-2.5-flash-image", False),
    "NAVER_CLIENT_ID": ("네이버 개발자센터 Client ID (블로그 검색)", "", True),
    "NAVER_CLIENT_SECRET": ("네이버 개발자센터 Client Secret", "", True),
    "NAVER_AD_API_KEY": ("네이버 검색광고 API 액세스 라이선스 (검색량)", "", True),
    "NAVER_AD_SECRET_KEY": ("네이버 검색광고 API 비밀키", "", True),
    "NAVER_AD_CUSTOMER_ID": ("네이버 검색광고 CUSTOMER_ID", "", True),
    "BRAND_PROFILE": (
        "브랜드 소개 (모든 글에 반영)",
        "울산 헬스장 'B-Move Gym'. 1:1 PT, 체형교정, 다이어트 전문. 친근하지만 전문적인 말투.",
        False,
    ),
}


def _from_secrets(key: str) -> str:
    try:
        import streamlit as st

        return str(st.secrets.get(key, ""))
    except Exception:
        return ""


def get(key: str) -> str:
    default = SETTINGS.get(key, ("", "", False))[1]
    return os.environ.get(key) or _from_secrets(key) or db.get_setting(key) or default


def source(key: str) -> str:
    if os.environ.get(key):
        return "환경변수"
    if _from_secrets(key):
        return "secrets.toml"
    if db.get_setting(key):
        return "관리자 설정"
    return "기본값" if SETTINGS.get(key, ("", "", False))[1] else "미설정"


def has(*keys: str) -> bool:
    return all(get(k) for k in keys)
