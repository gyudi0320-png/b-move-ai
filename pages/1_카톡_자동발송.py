import sys
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))
import crm

st.set_page_config(page_title="B-Move 이벤트 발송", page_icon="💬", layout="wide")
st.title("💬 카톡·문자 이벤트 발송")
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


def ready(channel):
    return bool(api_key and api_secret and (pf_id or channel == crm.SMS))


tab_message, tab_send, tab_direct, tab_result = st.tabs(["1️⃣ 이벤트·문구", "2️⃣ 명단·발송", "3️⃣ 복사해서 직접 보내기", "4️⃣ 결과"])
found = None

with tab_message:
    settings["mode"] = st.radio("발송 방법", crm.MODES, crm.MODES.index(settings["mode"]), horizontal=True)
    if settings["mode"] != crm.KAKAO_ONLY:
        c1, c2 = st.columns(2)
        settings["sender"] = c1.text_input("문자 발신번호", settings["sender"], placeholder="예: 052-000-0000",
                                           help="솔라피에 미리 등록한 번호만 쓸 수 있습니다.")
        settings["opt_out_number"] = c2.text_input(
            "무료수신거부 번호", settings["opt_out_number"], help="기본값은 솔라피 공용 번호입니다.")
        st.caption("문자에서는 이모지가 자동으로 빠지고, 버튼은 링크 주소로 들어갑니다.")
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
        channel = crm.SMS if settings["mode"] == crm.SMS_ONLY else crm.KAKAO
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
            channels = {crm.KAKAO_THEN_SMS: [crm.KAKAO, crm.SMS], crm.KAKAO_ONLY: [crm.KAKAO]}.get(
                settings["mode"], [crm.SMS])
            test_phone = st.text_input("내 번호로 먼저 받아보기", placeholder="010-0000-0000")
            for col, ch in zip(st.columns(len(channels)), channels):
                preview = crm.render(who, settings, today, history.variant(who.phone), ch)
                col.markdown(f"**{ch}**")
                col.code(preview, language=None, wrap_lines=True)
                if not col.button(f"🧪 테스트 {ch} 1건", disabled=not (ready(ch) and test_phone)):
                    continue
                phone = crm.clean_phone(test_phone)
                if not phone:
                    col.error("휴대폰 번호를 확인해 주세요.")
                elif not crm.in_send_window(now):
                    col.error("광고는 09:00~20:30 사이에만 보낼 수 있습니다.")
                elif too_long := crm.length_error(preview, ch):
                    col.error(too_long)
                else:
                    try:
                        me = crm.Target("테스트", phone, who.segment, who.expiry, preview)
                        get_service().send(crm.build_messages([me], settings, pf_id, ch))
                        col.success("접수했습니다. 휴대폰을 확인해 주세요."
                                    + (" (채널 친구여야 도착합니다)" if ch == crm.KAKAO else ""))
                    except Exception as e:
                        col.error(f"발송 오류: {e!r}")

            agreed = st.checkbox(f"내용을 확인했고 {len(targets)}명에게 {channel}을 실제로 보냅니다."
                                 .replace("문자을", "문자를"))
            if st.button(f"🚀 {channel} 보내기", type="primary", disabled=not (ready(channel) and agreed)):
                try:
                    r = crm.send(targets, settings, pf_id, get_service(), history, now, channel)
                    st.success(f"접수 {r['accepted']}명 · 접수 실패 {r['failed']}명. 도착 여부는 '결과'에서 확인하세요.")
                except Exception as e:
                    st.error(f"발송 오류: {e!r}")
            if not ready(channel):
                st.caption("왼쪽에 솔라피 키와 pfId를 넣어야 보낼 수 있습니다.")

        if settings["mode"] == crm.KAKAO_THEN_SMS:
            st.divider()
            st.subheader("카톡을 못 받은 분께 문자 보내기")
            st.caption("카톡을 보내고 몇 분 뒤에 결과를 확인하세요. 전에 카톡을 받다가 못 받게 된 분은 "
                       "채널을 차단한 것으로 보고 문자도 보내지 않습니다.")
            if st.button("🔄 카톡 결과 확인", disabled=not ready(crm.SMS)):
                try:
                    waiting = history.refresh(get_service(), now)
                    st.info(f"확인했습니다. 결과를 기다리는 카톡이 {waiting}건 있습니다.")
                except Exception as e:
                    st.error(f"조회 오류: {e!r}")
            # 수신거부·동의·재등록 여부는 지금 올린 명단으로 다시 확인된 사람만 남는다
            missed = [t for t in history.filter_fallback(found, now) if t.segment in chosen][: settings["daily_limit"]]
            if missed:
                sms_err = crm.settings_error(settings, today, {t.segment for t in missed})
                if sms_err:
                    st.warning(sms_err)
                sms_ok = st.checkbox(f"카톡을 못 받은 {len(missed)}명에게 문자를 실제로 보냅니다.")
                if st.button("📩 문자 보내기", type="primary", disabled=not (ready(crm.SMS) and sms_ok and not sms_err)):
                    try:
                        r = crm.send(missed, settings, pf_id, get_service(), history, now, crm.SMS, fallback=True)
                        st.success(f"문자 접수 {r['accepted']}명 · 접수 실패 {r['failed']}명")
                    except Exception as e:
                        st.error(f"발송 오류: {e!r}")
            else:
                st.info("지금 문자로 보낼 분이 없습니다.")

with tab_direct:
    st.caption("문구 오른쪽 위 복사 버튼을 누르고 카톡에 붙여넣어 보낸 뒤 '보냈어요'를 눌러주세요. "
               "표시한 분은 자동 발송에서도 빠져서 두 번 가지 않습니다. 솔라피 키는 필요 없습니다.")
    if not crm.in_send_window(now):
        st.warning("광고는 밤 9시부터 아침 8시까지 보낼 수 없습니다. 지금은 복사만 해두고 09:00~20:30에 보내주세요.")

    def mark_sent(target):
        crm.History().mark_direct(target, datetime.now(crm.KST), settings["cooldown_days"])
        st.session_state["last_direct"] = (target.name, target.phone)

    def undo_sent():
        crm.History().undo_direct(st.session_state.pop("last_direct")[1])

    if last := st.session_state.get("last_direct"):
        c1, c2 = st.columns([4, 1])
        c1.success(f"{last[0]}님을 보낸 것으로 표시했습니다.")
        c2.button("↩️ 취소", on_click=undo_sent)

    if found is None:
        st.info("'명단·발송' 탭에서 회원 명단을 먼저 올려주세요.")
    else:
        group = st.selectbox("그룹", ["전체"] + crm.SEGMENTS)
        waiting = history.filter_new(found, now, settings["cooldown_days"]) + history.filter_fallback(found, now)
        waiting = [t for t in waiting if group in ("전체", t.segment)]
        # 직접 보낼 때는 문자 발신번호가 없어도 된다
        direct_err = crm.settings_error({**settings, "mode": crm.KAKAO_ONLY}, today, {t.segment for t in waiting})
        if not waiting:
            st.info("보낼 분이 없습니다.")
        elif direct_err:
            st.warning(direct_err)
        else:
            st.write(f"**남은 분 {len(waiting)}명**" + (" (20명씩 표시)" if len(waiting) > 20 else ""))
            for t in waiting[:20]:
                with st.container(border=True):
                    c1, c2 = st.columns([4, 1])
                    c1.markdown(f"**{t.name}** · {t.segment} · {t.phone[:3]}-{t.phone[3:7]}-{t.phone[7:]}")
                    c2.button("✅ 보냈어요", key=f"sent_{t.phone}", on_click=mark_sent, args=(t,))
                    st.code(crm.render(t, settings, today, history.variant(t.phone), crm.DIRECT),
                            language=None, wrap_lines=True)

with tab_result:
    st.caption("'카톡실패'는 채널 친구가 아닌 분 등 카톡을 못 받은 분입니다. 상세 사유는 솔라피 콘솔에서 볼 수 있어요.")
    if st.button("🔄 최근 발송 결과 조회", disabled=not ready(crm.SMS)):
        try:
            log = crm.History()
            log.refresh(get_service(), now)
            rows = [[at[:16].replace("T", " "), ch, status, n] for at, ch, status, n in log.summary()]
            st.dataframe(pd.DataFrame(rows, columns=["보낸 시각", "방법", "상태", "인원"]), hide_index=True)
        except Exception as e:
            st.error(f"조회 오류: {e!r}")
