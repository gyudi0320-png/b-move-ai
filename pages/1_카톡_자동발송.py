import sys
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))
import crm

st.set_page_config(page_title="B-Move 카톡 발송", page_icon="💬", layout="wide")
st.title("💬 카톡 이벤트 발송")
st.markdown("명단을 올리면 **미스자 · 이탈자 · 재등록 예상자**를 나눠서 대화하듯 이벤트를 알려드립니다.")

now = datetime.now(crm.KST)
today = now.date()
settings = crm.load_settings()

with st.sidebar:
    st.header("🔑 발송 설정")
    api_key = st.text_input("솔라피 API Key", type="password")
    api_secret = st.text_input("솔라피 API Secret", type="password")
    pf_id = st.text_input("카카오 채널 pfId", help="솔라피에 카카오 채널을 연동하면 나오는 값입니다.")
    gemini_key = st.text_input("Gemini API Key (AI 문구용, 선택)", type="password")
ready = all([api_key, api_secret, pf_id])


def get_service():
    from solapi import SolapiMessageService
    return SolapiMessageService(api_key, api_secret)


def ai_templates(segment, event):
    import google.generativeai as genai

    genai.configure(api_key=gemini_key)
    names = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
    model = next((n for n in names if "flash" in n), names[0])
    # 회원 개인정보는 보내지 않고 빈칸이 있는 문구만 받는다
    prompt = f"""울산 헬스장 매니저가 {segment}에게 보낼 카카오톡 문구 3개를 써줘.
미스자=상담만 받고 등록 안 한 분, 이탈자=회원권이 끝난 뒤 재등록 안 한 분, 재등록 예상자=만료가 곧 다가오는 회원.
이벤트: {event}
규칙: 친한 매니저가 말 걸듯 자연스러운 존댓말, 3~5줄, 이모지는 최대 1개, 부담 주지 않는 질문이나 제안으로 마무리.
이벤트에 없는 혜택이나 사실은 지어내지 마. 첫 줄에 헬스장 이름을 밝혀.
이름은 {{이름}}, 헬스장은 {{헬스장}}, 이벤트 내용은 {{이벤트}}로 그대로 쓰고 셋 다 꼭 넣어.
{"만료일은 {만료일}로 써도 돼." if segment == crm.RENEWAL else ""}
설명 없이 문구만, 문구 사이는 --- 한 줄로 구분해."""
    found = [t.strip() for t in genai.GenerativeModel(model).generate_content(prompt).text.split("---")]
    return [t for t in found if t and not crm.template_error(t)]


tab_message, tab_send, tab_result = st.tabs(["1️⃣ 이벤트·문구", "2️⃣ 명단·발송", "3️⃣ 결과"])

with tab_message:
    st.caption("쓸 수 있는 빈칸: {이름} {헬스장} {이벤트} · 재등록 예상자는 {만료일} {남은기간}도 가능")
    for seg in crm.SEGMENTS:
        with st.expander(seg, expanded=True):
            event = st.text_input(
                "이벤트 내용", settings["events"][seg], key=f"event_{seg}",
                placeholder="예: 1개월 추가 혜택",
                help="문장 중간에 들어가니 '~ 혜택', '~ 이벤트'처럼 짧은 명사로 쓰면 자연스럽습니다.")
            box = f"tpl_{seg}"
            if box not in st.session_state:
                st.session_state[box] = "\n---\n".join(settings["templates"][seg])
            if st.button("✨ AI로 새 문구 만들기", key=f"ai_{seg}", disabled=not (gemini_key and event)):
                try:
                    if made := ai_templates(seg, event):
                        st.session_state[box] = "\n---\n".join(made)
                    else:
                        st.warning("쓸 만한 문구가 나오지 않았어요. 다시 눌러주세요.")
                except Exception as e:
                    st.error(f"AI 문구 생성 실패: {e}")
            text = st.text_area("문구 (여러 개는 --- 줄로 구분, 보낼 때마다 번갈아 사용)", key=box, height=260)
            settings["events"][seg] = event
            settings["templates"][seg] = [t.strip() for t in text.split("\n---\n") if t.strip()]

    c1, c2, c3 = st.columns(3)
    saved_end = date.fromisoformat(settings["event_end"]) if settings["event_end"] else today + timedelta(days=14)
    settings["event_end"] = c1.date_input("이벤트 종료일 (지나면 발송 안 함)", saved_end).isoformat()
    settings["button_name"] = c2.text_input("버튼 이름 (선택)", settings["button_name"], placeholder="예: 상담 예약하기")
    settings["button_url"] = c3.text_input("버튼 링크 (선택)", settings["button_url"], placeholder="https://")
    c1, c2, c3, c4 = st.columns(4)
    settings["renewal_days"] = c1.number_input("만료 며칠 전부터 재등록 예상자", 1, 90, settings["renewal_days"])
    settings["lapsed_max_days"] = c2.number_input("만료 후 며칠까지 이탈자", 1, 730, settings["lapsed_max_days"])
    settings["miss_max_days"] = c3.number_input("상담 후 며칠까지 미스자", 2, 365, settings["miss_max_days"])
    settings["cooldown_days"] = c4.number_input("같은 분께 재발송 간격(일)", 7, 365, settings["cooldown_days"])
    if st.button("💾 저장 (자동 발송에도 적용)", type="primary"):
        filled = [s for s in crm.SEGMENTS if settings["events"][s].strip()]
        if err := crm.settings_error(settings, today, filled):
            st.error(err)
        else:
            crm.save_settings(settings)
            st.success("저장했습니다.")

with tab_send:
    sample = BytesIO()
    pd.DataFrame([
        ["김미스", "010-0000-0001", str(today - timedelta(days=7)), "", "Y", ""],
        ["이이탈", "010-0000-0002", "", str(today - timedelta(days=40)), "Y", ""],
        ["박연장", "010-0000-0003", "", str(today + timedelta(days=7)), "Y", ""],
    ], columns=crm.REQUIRED_COLUMNS).to_excel(sample, index=False)
    st.download_button("📄 명단 양식 받기", sample.getvalue(), "회원명단_양식.xlsx")
    uploaded = st.file_uploader("회원 명단 (엑셀/CSV)", type=["xlsx", "csv"])

    if uploaded:
        try:
            members = crm.read_members(uploaded, uploaded.name)
        except Exception as e:
            st.error(f"명단을 읽지 못했습니다: {e}")
            st.stop()
        if st.button("📌 이 명단을 매일 자동 발송에 사용"):
            crm.DATA_DIR.mkdir(exist_ok=True)
            members.to_excel(crm.MEMBERS_PATH, index=False)
            st.success("저장했습니다. 회원 정보가 바뀌면 다시 올려주세요.")

        history = crm.History()
        found, skipped = crm.classify(members, settings, today)
        targets = history.filter_new(found, now, settings["cooldown_days"])
        for col, seg in zip(st.columns(3), crm.SEGMENTS):
            col.metric(seg, f"{sum(t.segment == seg for t in targets)}명")
        if len(found) > len(targets):
            st.info(f"최근 {settings['cooldown_days']}일 안에 보낸 {len(found) - len(targets)}명은 뺐습니다.")
        if skipped:
            with st.expander(f"제외된 {len(skipped)}명"):
                st.dataframe(pd.DataFrame(skipped, columns=["이름", "이유"]), hide_index=True)

        chosen = st.multiselect("보낼 그룹", crm.SEGMENTS, default=crm.SEGMENTS)
        targets = [t for t in targets if t.segment in chosen][: settings["daily_limit"]]
        err = crm.settings_error(settings, today, {t.segment for t in targets})
        if not targets:
            st.info("보낼 분이 없습니다.")
        elif err:
            st.warning(err)
        else:
            st.subheader(f"미리보기 · 이번에 {len(targets)}명 (한 번에 최대 {settings['daily_limit']}명)")
            pick = st.selectbox("받는 분", range(len(targets)),
                                format_func=lambda i: f"{targets[i].name} ({targets[i].segment})")
            who = targets[pick]
            preview = crm.render(who, settings, today, history.variant(who.phone))
            st.code(preview, language=None, wrap_lines=True)

            test_phone = st.text_input("내 번호로 먼저 받아보기", placeholder="010-0000-0000")
            if st.button("🧪 테스트 1건 발송", disabled=not (ready and test_phone)):
                phone = crm.clean_phone(test_phone)
                if not phone:
                    st.error("휴대폰 번호를 확인해 주세요.")
                elif not crm.in_send_window(now):
                    st.error("광고 카톡은 09:00~20:30 사이에만 보낼 수 있습니다.")
                else:
                    try:
                        me = crm.Target("테스트", phone, who.segment, who.expiry, preview)
                        get_service().send(crm.build_messages([me], settings, pf_id))
                        st.success("접수했습니다. 카톡을 확인해 주세요. (채널 친구여야 도착합니다)")
                    except Exception as e:
                        st.error(f"발송 오류: {e!r}")

            agreed = st.checkbox(f"내용을 확인했고 {len(targets)}명에게 실제로 보냅니다.")
            if st.button("🚀 카톡 보내기", type="primary", disabled=not (ready and agreed)):
                try:
                    r = crm.send(targets, settings, pf_id, get_service(), history, now)
                    st.success(f"접수 {r['accepted']}명 · 접수 실패 {r['failed']}명. 도착 여부는 '결과'에서 확인하세요.")
                except Exception as e:
                    st.error(f"발송 오류: {e!r}")
            if not ready:
                st.caption("왼쪽에 솔라피 키와 pfId를 넣어야 보낼 수 있습니다.")

with tab_result:
    st.caption("채널 친구가 아닌 분은 접수가 되어도 도착하지 않습니다. 상세 사유는 솔라피 콘솔에서 볼 수 있어요.")
    if st.button("🔄 최근 발송 결과 조회", disabled=not ready):
        rows = []
        try:
            for group_id, sent_at, total in crm.History().groups():
                count = get_service().get_group(group_id).count
                rows.append([sent_at[:16].replace("T", " "), total, count.sent_success, count.sent_pending, group_id])
            st.dataframe(pd.DataFrame(rows, columns=["보낸 시각", "인원", "도착", "대기 중", "그룹 ID"]), hide_index=True)
        except Exception as e:
            st.error(f"조회 오류: {e!r}")
