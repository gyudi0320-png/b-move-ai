import streamlit as st

from blogapp import config, db

user = st.session_state.user
st.title("💪 B-Move AI 블로그 스튜디오")
st.markdown(
    """
**작업 순서**
1. **키워드 추천** — 검색량은 많고 블로그 문서는 적은 '황금 키워드'를 찾습니다.
2. **경쟁 글 분석** — 그 키워드로 상위 노출된 글의 분량, 사진 수, 구성을 분석합니다.
3. **AI 글쓰기** — 분석 결과를 반영해 우리 브랜드 말투로 글을 씁니다.
4. **이미지 · 업로드** — 섹션별 이미지를 만들고, 네이버 블로그에 올릴 패키지를 받습니다.
"""
)

c1, c2, c3 = st.columns(3)
c1.metric("팀 전체 글", len(db.list_posts()))
c2.metric("내 글", len(db.list_posts(user_id=user["id"])))
c3.metric("업로드 대기", len(db.list_posts(status="ready")))

missing = [
    label
    for label, keys in {
        "Gemini (글/이미지)": ["GEMINI_API_KEY"],
        "네이버 검색 API (경쟁 글)": ["NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"],
        "네이버 검색광고 API (검색량)": ["NAVER_AD_API_KEY", "NAVER_AD_SECRET_KEY", "NAVER_AD_CUSTOMER_ID"],
    }.items()
    if not config.has(*keys)
]
if missing:
    msg = "아직 등록되지 않은 API: " + ", ".join(missing)
    if user["role"] == "admin":
        st.warning(msg + " → 왼쪽 '관리자' 메뉴에서 등록해 주세요.")
    else:
        st.warning(msg + " → 관리자에게 등록을 요청해 주세요.")

st.subheader("최근 팀 작업")
rows = db.list_posts()[:10]
if not rows:
    st.caption("아직 작성된 글이 없습니다.")
for r in rows:
    st.markdown(f"- `{r['status']}` **{r['title']}** — {r['display_name']} · {r['updated_at'][:16].replace('T', ' ')}")
