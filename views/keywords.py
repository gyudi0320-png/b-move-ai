import pandas as pd
import streamlit as st

from blogapp import ai, config, db, naver_api

user = st.session_state.user
st.title("🔎 1. 키워드 추천")
st.caption("검색량(네이버 검색광고) ÷ 블로그 문서 수(네이버 검색)로 경쟁이 덜한 키워드를 찾습니다.")

has_ad = config.has("NAVER_AD_API_KEY", "NAVER_AD_SECRET_KEY", "NAVER_AD_CUSTOMER_ID")
has_search = config.has("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET")

with st.form("kw"):
    seeds = st.text_input("시드 키워드 (쉼표로 최대 5개)", placeholder="울산 헬스장, 라운드숄더, 다이어트 식단")
    c1, c2 = st.columns(2)
    min_total = c1.number_input("최소 월간 검색량", 0, 100000, 100, step=50)
    top_n = c2.slider("문서 수 조회할 키워드 수", 5, 50, 20, help="검색 API 호출 수 = 이 숫자")
    go = st.form_submit_button("키워드 찾기", type="primary")

if go and seeds.strip():
    seed_list = [s.strip() for s in seeds.split(",") if s.strip()]
    if has_ad:
        try:
            with st.spinner("네이버에서 연관 키워드와 검색량을 가져오는 중..."):
                stats = naver_api.related_keywords(seed_list)
                stats = [s for s in stats if s.total >= min_total]
            if has_search:
                with st.spinner(f"상위 {top_n}개 키워드의 블로그 문서 수를 세는 중..."):
                    stats = naver_api.enrich_with_docs(stats, top_n=top_n)
            result = [s.as_dict() for s in stats]
            st.session_state.kw_result = result
            st.session_state.kw_mode = "api"
            db.save_keyword_search(user["id"], seeds, result[:100])
            db.log_usage(user["id"], "keyword_search")
        except naver_api.NaverAPIError as e:
            st.error(str(e))
    else:
        st.info("검색광고 API 키가 없어 AI 추천만 제공합니다. (실제 검색량 없음)")
        try:
            with st.spinner("AI가 키워드를 고르는 중..."):
                st.session_state.kw_result = ai.suggest_keywords(seeds)
                st.session_state.kw_mode = "ai"
            db.log_usage(user["id"], "keyword_ai")
        except ai.AIError as e:
            st.error(str(e))

result = st.session_state.get("kw_result")
if result:
    if st.session_state.get("kw_mode") == "api":
        df = pd.DataFrame(result).rename(
            columns={
                "keyword": "키워드", "pc": "PC", "mobile": "모바일", "total": "월간 검색량",
                "comp_idx": "광고경쟁", "docs": "블로그 문서수", "ratio": "포화도", "grade": "등급",
            }
        )
        only_good = st.toggle("황금/추천 키워드만 보기")
        if only_good:
            df = df[df["등급"].str.contains("황금|추천", na=False)]
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption("포화도 = 블로그 문서 수 ÷ 월간 검색량. 1 미만 🥇황금, 5 미만 🥈추천.")
        options = df["키워드"].tolist()
    else:
        df = pd.DataFrame(result)
        st.dataframe(df, use_container_width=True, hide_index=True)
        options = df["keyword"].tolist() if "keyword" in df else []

    if options:
        pick = st.selectbox("다음 단계로 가져갈 키워드", options)
        if st.button("🏆 이 키워드로 경쟁 글 분석하기", type="primary"):
            st.session_state.target_keyword = pick
            st.switch_page("views/competitors.py")

with st.expander("팀의 최근 키워드 조회 기록"):
    for r in db.recent_keyword_searches():
        st.markdown(f"- **{r['seed']}** — {r['display_name']} · {r['created_at'][:16].replace('T', ' ')}")
