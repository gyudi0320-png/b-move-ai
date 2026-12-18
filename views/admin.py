import pandas as pd
import streamlit as st

from blogapp import auth, config, db

user = st.session_state.user
if user["role"] != "admin":
    st.error("관리자만 볼 수 있습니다.")
    st.stop()

st.title("⚙️ 관리자")
tab_keys, tab_users, tab_usage = st.tabs(["🔑 API 키 · 브랜드", "👥 팀원 관리", "📊 사용량"])

with tab_keys:
    st.caption(
        "여기 저장한 값은 팀 전체가 같이 씁니다. 환경변수나 `.streamlit/secrets.toml`에 같은 이름이 있으면 그 값이 우선합니다. "
        "비워두고 저장하면 기존 값을 유지합니다."
    )
    with st.form("keys"):
        new_vals = {}
        for key, (label, default, secret) in config.SETTINGS.items():
            src = config.source(key)
            help_txt = f"현재: {src}"
            if key == "BRAND_PROFILE":
                new_vals[key] = st.text_area(label, config.get(key), help=help_txt, height=100)
            elif secret:
                new_vals[key] = st.text_input(f"{label}  ·  {src}", type="password", placeholder="변경할 때만 입력")
            else:
                new_vals[key] = st.text_input(label, config.get(key), help=help_txt)
        if st.form_submit_button("저장", type="primary"):
            for k, v in new_vals.items():
                if v.strip():
                    db.set_setting(k, v.strip())
            st.success("저장했습니다.")
            st.rerun()
    st.markdown(
        """
**API 키 받는 곳**
- Gemini: [Google AI Studio](https://aistudio.google.com/apikey)
- 네이버 검색 API: [네이버 개발자센터](https://developers.naver.com/apps) → 애플리케이션 등록 → '검색' 선택
- 네이버 검색광고 API: [searchad.naver.com](https://searchad.naver.com) → 도구 → API 사용 관리
"""
    )

with tab_users:
    with st.form("add_user", clear_on_submit=True):
        st.markdown("**팀원 추가**")
        c1, c2, c3, c4 = st.columns(4)
        uname = c1.text_input("아이디")
        dname = c2.text_input("이름")
        pw = c3.text_input("임시 비밀번호 (8자 이상)", type="password")
        role = c4.selectbox("권한", ["member", "admin"], format_func=lambda r: "관리자" if r == "admin" else "팀원")
        if st.form_submit_button("추가", type="primary"):
            if not uname or len(pw) < 8:
                st.error("아이디와 8자 이상 비밀번호를 입력해 주세요.")
            elif db.get_user_by_username(uname.strip()):
                st.error("이미 있는 아이디입니다.")
            else:
                db.create_user(uname.strip(), dname.strip() or uname.strip(), auth.hash_password(pw), role)
                st.success(f"{uname} 계정을 만들었습니다. 아이디와 임시 비밀번호를 전달해 주세요.")

    st.markdown("**팀원 목록**")
    for u in db.list_users():
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([2, 1, 2, 1])
            c1.markdown(f"**{u['display_name']}** (`{u['username']}`)")
            is_self = u["id"] == user["id"]
            new_role = c2.selectbox(
                "권한", ["member", "admin"], index=0 if u["role"] == "member" else 1, key=f"role{u['id']}",
                format_func=lambda r: "관리자" if r == "admin" else "팀원", disabled=is_self, label_visibility="collapsed",
            )
            new_pw = c3.text_input("새 비밀번호", type="password", key=f"pw{u['id']}", placeholder="비밀번호 초기화", label_visibility="collapsed")
            active = c4.toggle("사용", value=bool(u["active"]), key=f"act{u['id']}", disabled=is_self)
            if st.button("변경 저장", key=f"save{u['id']}"):
                fields = {"role": new_role, "active": int(active)}
                if new_pw:
                    if len(new_pw) < 8:
                        st.error("비밀번호는 8자 이상이어야 합니다.")
                        st.stop()
                    fields["password_hash"] = auth.hash_password(new_pw)
                db.update_user(u["id"], **fields)
                st.success("저장했습니다.")
                st.rerun()

with tab_usage:
    days = st.select_slider("기간", [7, 30, 90], value=30, format_func=lambda d: f"최근 {d}일")
    rows = db.usage_summary(days)
    if rows:
        df = pd.DataFrame([dict(r) for r in rows]).pivot_table(
            index="display_name", columns="action", values="cnt", fill_value=0
        )
        st.dataframe(df, use_container_width=True)
        st.caption("image = 이미지 생성 횟수, write_post = 글 생성 횟수 (AI 비용의 대부분)")
    else:
        st.caption("기록이 없습니다.")
