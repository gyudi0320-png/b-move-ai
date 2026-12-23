"""매일 한 번 실행하는 자동 발송. 기본은 미리보기이고 --send를 붙여야 실제로 나간다.

필요한 환경변수: SOLAPI_API_KEY, SOLAPI_API_SECRET, KAKAO_PF_ID(문자만 쓸 때는 불필요)
"""
import argparse
import os
import sys
import time
from datetime import datetime, timedelta

import crm


WAIT_SECONDS, WAIT_TRIES = 20, 9  # 카톡 결과를 최대 3분 기다린다


def report(label, result):
    print(f"{label}: 접수 {result['accepted']}명, 접수 실패 {result['failed']}명 {result['group_id']}")


def main(argv=None, now=None):
    parser = argparse.ArgumentParser(description="미스자·이탈자·재등록 예상자 카톡·문자 자동 발송")
    parser.add_argument("--send", action="store_true", help="실제로 발송")
    args = parser.parse_args(argv)
    now = now or datetime.now(crm.KST)
    today = now.date()

    if not crm.MEMBERS_PATH.exists():
        print("회원 명단이 없습니다. 화면에서 명단을 먼저 저장해 주세요.")
        return 1
    settings = crm.load_settings()
    members = crm.read_members(crm.MEMBERS_PATH, crm.MEMBERS_PATH.name)
    targets, skipped = crm.classify(members, settings, today)
    # 이벤트를 비워 둔 그룹은 자동 발송에서 뺀다
    targets = [t for t in targets if settings["events"].get(t.segment, "").strip()]
    history = crm.History()
    mode = settings["mode"]
    channel = crm.SMS if mode == crm.SMS_ONLY else crm.KAKAO
    fresh = history.filter_new(targets, now, settings["cooldown_days"])[: settings["daily_limit"]]
    print(f"[{now:%Y-%m-%d %H:%M}] {channel} 발송 대상 {len(fresh)}명, 제외 {len(skipped)}명")
    if targets and (err := crm.settings_error(settings, today, {t.segment for t in targets})):
        print(err)
        return 1

    if not args.send:
        for t in fresh:
            text = crm.render(t, settings, today, history.variant(t.phone), channel)
            print(f"\n--- {t.segment} / {t.name}\n{text}")
        print("\n미리보기입니다. 실제로 보내려면 --send를 붙이세요.")
        return 0

    names = ["SOLAPI_API_KEY", "SOLAPI_API_SECRET"] + (["KAKAO_PF_ID"] if channel == crm.KAKAO else [])
    if missing := [n for n in names if not os.environ.get(n)]:
        print(f"환경변수가 없습니다: {', '.join(missing)}")
        return 1
    from solapi import SolapiMessageService

    service = SolapiMessageService(os.environ["SOLAPI_API_KEY"], os.environ["SOLAPI_API_SECRET"])
    pf_id = os.environ.get("KAKAO_PF_ID", "")
    try:
        # 어제까지의 결과부터 확인해야 채널을 차단한 분을 가려낼 수 있다
        history.refresh(service, now)
        if fresh:
            report(channel, crm.send(fresh, settings, pf_id, service, history, now, channel))
        if mode == crm.KAKAO_THEN_SMS:
            if fresh:
                for _ in range(WAIT_TRIES):
                    time.sleep(WAIT_SECONDS)
                    if not history.refresh(service, now):
                        break
            # 아직 결과가 안 나온 분은 내일 실행할 때 처리된다
            if history.filter_fallback(targets, now):
                sms_now = now + timedelta(seconds=1)
                report("카톡 못 받은 분 문자",
                       crm.send(targets, settings, pf_id, service, history, sms_now, crm.SMS, fallback=True))
    except Exception as e:
        print(f"발송 오류: {e!r}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
