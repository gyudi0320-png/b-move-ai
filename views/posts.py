import json

import streamlit as st
import streamlit.components.v1 as components

from blogapp import ai, db, render, workflow

user = st.session_state.user
st.title("🖼️ 4. 이미지 · 업로드")

STATUS = {"draft": "작성중", "ready": "업로드 대기", "uploaded": "업로드 완료"}

# ---------- 글 선택 ----------
c1, c2 = st.columns([1, 1])
scope = c1.radio("보기", ["팀 전체", "내 글"], horizontal=True)
status_filter = c2.selectbox("상태", ["전체", *STATUS.values()])
rev = {v: k for k, v in STATUS.items()}
rows = db.list_posts(
    user_id=user["id"] if scope == "내 글" else None,
    status=None if status_filter == "전체" else rev[status_filter],
)
if not rows:
    st.info("아직 글이 없습니다. '3. AI 글쓰기'에서 먼저 글을 만들어 주세요.")
    st.stop()

ids = [r["id"] for r in rows]
labels = {r["id"]: f"[{STATUS.get(r['status'], r['status'])}] {r['title']} — {r['display_name']}" for r in rows}
sel = st.session_state.get("selected_post")
post_id = st.selectbox("글 선택", ids, index=ids.index(sel) if sel in ids else 0, format_func=lambda i: labels[i])
st.session_state.selected_post = post_id

row, content, images = workflow.load_post(post_id)
can_delete = user["role"] == "admin" or row["user_id"] == user["id"]
st.caption(f"작성자 {row['display_name']} · 키워드 ‘{row['keyword']}’ · {render.char_count(content):,}자 · 수정 {row['updated_at'][:16].replace('T', ' ')}")

tab_edit, tab_img, tab_up = st.tabs(["✏️ 글 수정", "🖼️ 이미지", "🚀 업로드"])

# ---------- 글 수정 ----------
with tab_edit:
    with st.form(f"edit_{post_id}"):
        title = st.text_input("제목", content["title"])
        if content.get("title_candidates"):
            st.caption("다른 제목 후보: " + " / ".join(content["title_candidates"]))
        intro = st.text_area("도입부", content.get("intro", ""), height=120)
        new_sections = []
        for i, s in enumerate(content.get("sections", []), 1):
            st.markdown(f"**섹션 {i}**")
            h = st.text_input("소제목", s["heading"], key=f"h{post_id}_{i}")
            b = st.text_area("본문", s["body"], height=180, key=f"b{post_id}_{i}")
            p = st.text_input("이미지 프롬프트 (영어)", s.get("image_prompt", ""), key=f"p{post_id}_{i}")
            new_sections.append({**s, "heading": h, "body": b, "image_prompt": p})
        outro = st.text_area("마무리", content.get("outro", ""), height=100)
        tags = st.text_input("해시태그 (쉼표 구분)", ", ".join(content.get("hashtags", [])))
        thumb = st.text_input("대표 이미지 프롬프트 (영어)", content.get("thumbnail_prompt", ""))
        if st.form_submit_button("💾 저장", type="primary"):
            content.update(
                title=title, intro=intro, sections=new_sections, outro=outro, thumbnail_prompt=thumb,
                hashtags=[t.strip().lstrip("#") for t in tags.split(",") if t.strip()],
            )
            db.update_post(post_id, title=title, content_json=json.dumps(content, ensure_ascii=False))
            st.success("저장했습니다.")
            st.rerun()
    if can_delete:
        with st.popover("🗑️ 글 삭제"):
            st.write("정말 삭제할까요? 되돌릴 수 없습니다.")
            if st.button("삭제", type="primary", key=f"del{post_id}"):
                db.delete_post(post_id)
                st.session_state.pop("selected_post", None)
                st.rerun()

# ---------- 이미지 ----------
with tab_img:
    style = st.text_input(
        "공통 이미지 스타일 (선택)",
        placeholder="예: bright modern gym interior, warm tone, photorealistic",
        key=f"style{post_id}",
    )
    slots = workflow.image_slots(content)
    by_slot = render.images_by_slot(images)
    missing = [s for s in slots if s[0] not in by_slot]
    b1, b2 = st.columns(2)
    run_all = b1.button(f"✨ 없는 이미지 모두 생성 ({len(missing)}장)", type="primary", disabled=not missing)
    redo_all = b2.button(f"🔁 전체 다시 생성 ({len(slots)}장)")
    todo = missing if run_all else slots if redo_all else []
    if todo:
        bar = st.progress(0.0, text="이미지 생성 중...")
        for n, (slot, prompt, label) in enumerate(todo, 1):
            try:
                images = workflow.generate_image_for_slot(post_id, slot, prompt, style, images)
                db.log_usage(user["id"], "image")
            except ai.AIError as e:
                st.warning(f"{label}: {e}")
            bar.progress(n / len(todo), text=f"{n}/{len(todo)} · {label}")
        st.rerun()

    for slot, prompt, label in slots:
        with st.container(border=True):
            ic, tc = st.columns([1, 2])
            with ic:
                if slot in by_slot:
                    st.image(by_slot[slot]["path"], use_container_width=True)
                else:
                    st.caption("이미지 없음")
            with tc:
                st.markdown(f"**{label}**")
                st.caption(prompt)
                if st.button("이 이미지 생성/재생성", key=f"gen{post_id}_{slot}"):
                    try:
                        with st.spinner("생성 중..."):
                            workflow.generate_image_for_slot(post_id, slot, prompt, style, images)
                        db.log_usage(user["id"], "image")
                        st.rerun()
                    except ai.AIError as e:
                        st.error(str(e))
                up = st.file_uploader("내 사진으로 교체", type=["png", "jpg", "jpeg", "webp"], key=f"up{post_id}_{slot}")
                if up is not None and st.button("업로드한 사진 사용", key=f"use{post_id}_{slot}"):
                    workflow.set_uploaded_image(post_id, slot, up.getvalue(), images)
                    st.rerun()

# ---------- 업로드 ----------
with tab_up:
    st.markdown(
        """
네이버 블로그는 글쓰기 공식 API가 없어서 두 가지 방법을 제공합니다.

**A. 복사해서 붙여넣기 (가장 안전)** — 아래 미리보기를 복사해 네이버 에디터에 붙여넣고, 사진은 ZIP에서 끌어다 놓으세요.

**B. 내 PC에서 자동 업로드 (실험 기능)** — ZIP을 받은 뒤 `tools/naver_upload.py`를 실행하면 브라우저가 열려 제목·본문·사진을 넣고 **임시저장**까지 합니다. 발행 버튼은 직접 확인 후 누르세요.
"""
    )
    zip_bytes = render.export_zip(post_id, content, images)
    d1, d2 = st.columns(2)
    d1.download_button(
        "📦 업로드 패키지(ZIP) 받기", zip_bytes, file_name=f"post_{post_id}.zip", mime="application/zip",
        type="primary", use_container_width=True,
    )
    d2.download_button(
        "📄 HTML 받기", render.to_html(content, images), file_name=f"post_{post_id}.html", mime="text/html",
        use_container_width=True,
    )
    st.code(f"python tools/naver_upload.py post_{post_id}.zip --blog-id 내블로그아이디", language="bash")

    html_doc = render.to_html(content, images)
    copy_js = json.dumps(html_doc)
    text_js = json.dumps(render.to_text(content))
    components.html(
        f"""
<button id="cp" style="padding:8px 14px;border-radius:8px;border:0;background:#03c75a;color:#fff;font-weight:600;cursor:pointer">
📋 서식 포함 본문 복사 (네이버 에디터에 붙여넣기)</button> <span id="msg" style="font-family:sans-serif;font-size:13px"></span>
<script>
document.getElementById('cp').onclick = async () => {{
  const msg = document.getElementById('msg');
  try {{
    await navigator.clipboard.write([new ClipboardItem({{
      'text/html': new Blob([{copy_js}], {{type: 'text/html'}}),
      'text/plain': new Blob([{text_js}], {{type: 'text/plain'}})
    }})]);
    msg.textContent = '복사됨! 네이버 에디터 본문에 붙여넣으세요.';
  }} catch (e) {{ msg.textContent = '브라우저가 복사를 막았습니다. 아래 텍스트 복사를 이용하세요.'; }}
}};
</script>""",
        height=50,
    )
    with st.expander("텍스트만 복사 (오른쪽 위 복사 아이콘)"):
        st.code(render.to_text(content), language=None, wrap_lines=True)
    with st.expander("미리보기", expanded=True):
        st.html(html_doc)

    st.divider()
    s1, s2 = st.columns([1, 2])
    new_status = s1.selectbox(
        "상태", list(STATUS.keys()), index=list(STATUS).index(row["status"]), format_func=STATUS.get, key=f"st{post_id}"
    )
    url = s2.text_input("발행된 글 주소 (선택)", row["naver_url"] or "", key=f"url{post_id}")
    if st.button("상태 저장", key=f"save_st{post_id}"):
        db.update_post(post_id, status=new_status, naver_url=url.strip() or None)
        st.success("저장했습니다.")
        st.rerun()
