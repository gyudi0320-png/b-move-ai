import pandas as pd
import streamlit as st

from blogapp import ai, competitor, db, naver_api

user = st.session_state.user
st.title("🏆 2. 경쟁 글 분석")
st.caption("네이버 블로그 검색 상위 글을 열어 분량·사진·소제목을 분석하고, 이길 수 있는 기획을 제안합니다.")

with st.form("comp"):
    keyword = st.text_input("분석할 키워드", value=st.session_state.get("target_keyword", ""))
    c1, c2 = st.columns(2)
    n = c1.slider("분석할 상위 글 수", 3, 20, 10)
    fetch = c2.toggle("본문까지 열어서 분석", value=True, help="끄면 제목/요약만 봅니다 (빠름)")
    go = st.form_submit_button("분석 시작", type="primary")

if go and keyword.strip():
    try:
        with st.spinner("상위 노출 글을 가져오는 중..."):
            posts = competitor.analyze_top_posts(keyword.strip(), n=n, fetch_body=fetch)
            summary = competitor.summarize(posts)
        st.session_state.comp = {
            "keyword": keyword.strip(),
            "posts": [p.as_dict() for p in posts],
            "summary": summary,
            "insight": None,
        }
        st.session_state.target_keyword = keyword.strip()
        db.log_usage(user["id"], "competitor")
    except naver_api.NaverAPIError as e:
        st.error(str(e))

comp = st.session_state.get("comp")
if comp:
    s = comp["summary"]
    st.subheader(f"‘{comp['keyword']}’ 상위 글")
    if s.get("analyzed"):
        c = st.columns(4)
        c[0].metric("본문 글자수(중앙값)", f"{s['median_chars']:,}")
        c[1].metric("사진 수(중앙값)", s["median_images"])
        c[2].metric("키워드 반복(중앙값)", s["median_keyword_count"])
        c[3].metric("소제목 수(중앙값)", s["median_headings"])
        if s.get("top_tags"):
            st.caption("자주 쓰인 태그: " + ", ".join(f"#{t}({c})" for t, c in s["top_tags"]))

    df = pd.DataFrame(comp["posts"])[["rank", "title", "blogger", "postdate", "chars", "images", "keyword_count", "link"]]
    df.columns = ["순위", "제목", "블로거", "작성일", "글자수", "사진", "키워드수", "링크"]
    st.dataframe(df, use_container_width=True, hide_index=True, column_config={"링크": st.column_config.LinkColumn()})

    if st.button("🧠 AI로 상위노출 패턴 분석 + 기획 제안", type="primary"):
        try:
            with st.spinner("AI가 경쟁 글을 분석하는 중..."):
                comp["insight"] = ai.competitor_insight(comp["keyword"], comp["posts"], s)
            db.log_usage(user["id"], "competitor_ai")
        except ai.AIError as e:
            st.error(str(e))

    ins = comp.get("insight")
    if ins:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**상위 글 공통점**")
            for p in ins.get("patterns", []):
                st.markdown(f"- {p}")
            st.markdown("**우리가 차별화할 포인트**")
            for p in ins.get("gaps", []):
                st.markdown(f"- {p}")
        with c2:
            st.markdown("**추천 제목**")
            for p in ins.get("recommended_titles", []):
                st.markdown(f"- {p}")
            st.markdown("**추천 목차**")
            for i, p in enumerate(ins.get("recommended_outline", []), 1):
                st.markdown(f"{i}. {p}")
        st.caption(f"목표: 약 {ins.get('target_chars', '?')}자, 사진 {ins.get('target_images', '?')}장")

        if st.button("✍️ 이 분석으로 글쓰기", type="primary"):
            st.switch_page("views/write.py")
