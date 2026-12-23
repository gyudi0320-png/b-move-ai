import streamlit as st

from blogapp import ai, db, render, workflow

user = st.session_state.user
st.title("✍️ 3. AI 글쓰기")

comp = st.session_state.get("comp") or {}
insight = comp.get("insight")
default_kw = st.session_state.get("target_keyword", "")

if insight and comp.get("keyword") == default_kw:
    st.success(f"‘{default_kw}’ 경쟁 글 분석 결과를 글에 반영합니다.")
else:
    st.info("경쟁 글 분석 없이도 쓸 수 있지만, 2단계 분석을 거치면 상위노출 확률이 올라갑니다.")

with st.form("write"):
    keyword = st.text_input("메인 키워드", value=default_kw)
    c1, c2, c3 = st.columns(3)
    target = c1.selectbox("타겟 독자", ["3040 직장인", "20대 대학생", "주부/산후", "헬스 초보", "중장년", "전체"])
    tone = c2.selectbox("말투", ["친근한 존댓말 (~해요)", "전문가 설명체 (~입니다)", "후기/일기체"])
    default_len = int((insight or {}).get("target_chars") or 2000)
    length = c3.number_input("목표 글자수", 800, 6000, min(max(default_len, 800), 6000), step=100)
    extra = st.text_area(
        "추가 요청 (선택)",
        placeholder="예: 12월 PT 이벤트(10회 등록 시 2회 추가) 꼭 넣어줘 / 회원 후기 사례 하나 넣어줘",
    )
    auto_img = st.toggle("글 작성 후 이미지도 바로 생성", value=False, help="섹션 수만큼 이미지 API를 호출합니다")
    go = st.form_submit_button("🚀 글 쓰기", type="primary")

if go:
    if not keyword.strip():
        st.warning("키워드를 입력해 주세요.")
        st.stop()
    use_insight = insight if comp.get("keyword") == keyword.strip() else None
    try:
        with st.spinner("AI가 글을 쓰는 중입니다... (20~40초)"):
            content = ai.write_post(keyword.strip(), target, tone, int(length), use_insight, extra)
        post_id = db.create_post(user["id"], keyword.strip(), content["title"], content)
        db.log_usage(user["id"], "write_post")
    except ai.AIError as e:
        st.error(str(e))
        st.stop()

    if auto_img:
        images: list = []
        slots = workflow.image_slots(content)
        bar = st.progress(0.0, text="이미지 생성 중...")
        for idx, (slot, prompt, label) in enumerate(slots, 1):
            try:
                images = workflow.generate_image_for_slot(post_id, slot, prompt, "", images)
                db.log_usage(user["id"], "image")
            except ai.AIError as e:
                st.warning(f"{label}: {e}")
            bar.progress(idx / len(slots), text=f"이미지 {idx}/{len(slots)}")

    st.session_state.selected_post = post_id
    st.success(f"작성 완료! ({render.char_count(content):,}자) 4단계에서 이미지와 업로드를 진행하세요.")
    st.markdown(f"### {content['title']}")
    st.text(render.to_text(content)[:1500] + " ...")
    st.page_link("views/posts.py", label="🖼️ 이미지 · 업로드로 이동", icon="➡️")
