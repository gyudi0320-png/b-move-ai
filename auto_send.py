"""매일 한 번 실행하는 자동 발송. 기본은 미리보기이고 --send를 붙여야 실제로 나간다.

필요한 환경변수: SOLAPI_API_KEY, SOLAPI_API_SECRET, KAKAO_PF_ID
"""
import argparse
import os
import sys
from datetime import datetime

import crm


def main(argv=None, now=None):
    parser = argparse.ArgumentParser(description="미스자·이탈자·재등록 예상자 카톡 자동 발송")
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
    targets = history.filter_new(targets, now, settings["cooldown_days"])[: settings["daily_limit"]]
    print(f"[{now:%Y-%m-%d %H:%M}] 발송 대상 {len(targets)}명, 제외 {len(skipped)}명")
    if not targets:
        return 0
    if err := crm.settings_error(settings, today, {t.segment for t in targets}):
        print(err)
        return 1

    if not args.send:
        for t in targets:
            print(f"\n--- {t.segment} / {t.name}\n{crm.render(t, settings, today, history.variant(t.phone))}")
        print("\n미리보기입니다. 실제로 보내려면 --send를 붙이세요.")
        return 0

    names = ["SOLAPI_API_KEY", "SOLAPI_API_SECRET", "KAKAO_PF_ID"]
    if missing := [n for n in names if not os.environ.get(n)]:
        print(f"환경변수가 없습니다: {', '.join(missing)}")
        return 1
    from solapi import SolapiMessageService

    key, secret, pf_id = (os.environ[n] for n in names)
    try:
        result = crm.send(targets, settings, pf_id, SolapiMessageService(key, secret), history, now)
    except Exception as e:
        print(f"발송 오류: {e!r}")
        return 1
    print(f"접수 {result['accepted']}명, 접수 실패 {result['failed']}명, 그룹 {result['group_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
