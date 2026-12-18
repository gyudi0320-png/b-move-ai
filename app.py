"""B-Move AI 블로그 스튜디오 — 팀이 같이 쓰는 네이버 블로그 자동화 앱.

실행: streamlit run app.py
"""
import streamlit as st

from blogapp import auth, db

st.set_page_config(page_title="B-Move AI 블로그 스튜디오", page_icon="💪", layout="wide")
db.init_db()


def first_run_setup():
    st.title("💪 B-Move AI 블로그 스튜디오 — 처음 설정")
    st.info("아직 계정이 없습니다. 관리자 계정을 먼저 만들어 주세요. 팀원 계정은 로그인 후 '관리자' 메뉴에서 추가합니다.")
    with st.form("setup"):
        username = st.text_input("아이디")
        name = st.text_input("이름", value="매니저")
        pw = st.text_input("비밀번호 (8자 이상)", type="password")
        pw2 = st.text_input("비밀번호 확인", type="password")
        if st.form_submit_button("관리자 계정 만들기", type="primary"):
            if not username or len(pw) < 8:
                st.error("아이디와 8자 이상 비밀번호를 입력해 주세요.")
            elif pw != pw2:
                st.error("비밀번호가 서로 다릅니다.")
            else:
                db.create_user(username.strip(), name.strip() or username, auth.hash_password(pw), "admin")
                st.success("관리자 계정을 만들었습니다. 로그인해 주세요.")
                st.rerun()


def login_page():
    st.title("💪 B-Move AI 블로그 스튜디오")
    st.caption("키워드 추천 → 경쟁 글 분석 → AI 글쓰기 → 이미지 생성 → 네이버 업로드")
    with st.form("login"):
        username = st.text_input("아이디")
        pw = st.text_input("비밀번호", type="password")
        if st.form_submit_button("로그인", type="primary"):
            user = auth.authenticate(username, pw)
            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("아이디 또는 비밀번호가 맞지 않습니다.")


if db.count_users() == 0:
    first_run_setup()
    st.stop()

if "user" not in st.session_state:
    login_page()
    st.stop()

user = st.session_state.user
with st.sidebar:
    st.markdown(f"**{user['name']}** 님 ({'관리자' if user['role'] == 'admin' else '팀원'})")
    if st.button("로그아웃", use_container_width=True):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()

pages = {
    "블로그 작업": [
        st.Page("views/home.py", title="홈", icon="🏠", default=True),
        st.Page("views/keywords.py", title="1. 키워드 추천", icon="🔎"),
        st.Page("views/competitors.py", title="2. 경쟁 글 분석", icon="🏆"),
        st.Page("views/write.py", title="3. AI 글쓰기", icon="✍️"),
        st.Page("views/posts.py", title="4. 이미지 · 업로드", icon="🖼️"),
    ],
}
if user["role"] == "admin":
    pages["관리"] = [st.Page("views/admin.py", title="관리자", icon="⚙️")]

st.navigation(pages).run()
