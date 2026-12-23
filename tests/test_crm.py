import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace as NS

import httpx
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import auto_send
import crm

NOW = datetime(2026, 12, 23, 11, 0, tzinfo=crm.KST)
TODAY = NOW.date()


def members(*rows):
    return pd.DataFrame(rows, columns=crm.REQUIRED_COLUMNS)


@pytest.fixture
def settings():
    s = crm.load_settings("없는파일")
    s["events"] = {k: "1개월 추가 혜택" for k in crm.SEGMENTS}
    return s


class Service:
    def __init__(self, error=None, failed=()):
        self.error, self.failed, self.sent = error, failed, []

    def send(self, messages):
        self.sent += messages
        if self.error:
            raise self.error
        return NS(group_info=NS(group_id="G1"), failed_message_list=[NS(to=p) for p in self.failed])


def test_classify(settings):
    targets, skipped = crm.classify(members(
        ["미스", "1000000001", "2026.12.10", "", "Y", ""],
        ["이탈", "010-0000-0002", "", "2026-11-01", "동의", ""],
        ["연장", "010-0000-0003", "", "2026-12-30 00:00:00", "Y", "N"],
        ["오늘만료", "010-0000-0004", "", "20261223", "Y", ""],
        ["활동중", "010-0000-0005", "", "2027-06-01", "Y", ""],
        ["오래됨", "010-0000-0006", "", "2024-01-01", "Y", ""],
        ["미동의", "010-0000-0007", "", "2026-12-30", "", ""],
        ["거부", "010-0000-0008", "", "2026-12-30", "Y", "2026-01-01 요청"],
        ["날짜", "010-0000-0009", "", "내일", "Y", ""],
        ["번호", "123", "", "2026-12-30", "Y", ""],
    ), settings, TODAY)
    assert [(t.name, t.segment) for t in targets] == [
        ("미스", crm.MISS), ("이탈", crm.LAPSED), ("연장", crm.RENEWAL), ("오늘만료", crm.RENEWAL)]
    assert targets[0].phone == "01000000001"
    assert {n for n, _ in skipped} == {"미동의", "거부", "날짜", "번호"}


def test_renewed_member_and_opt_out_across_rows(settings):
    df = members(
        ["재등록", "010-0000-0001", "", "2027-06-01", "Y", ""],
        ["재등록", "01000000001", "", "2026-11-01", "Y", ""],
        ["거부", "010-0000-0002", "", "2026-11-01", "Y", ""],
        ["거부", "010-0000-0002", "2026-01-01", "", "Y", "Y"],
    )
    assert crm.classify(df, settings, TODAY)[0] == []


def test_every_default_template_renders_with_ad_label(settings):
    for seg in crm.SEGMENTS:
        for i in range(2):
            text = crm.render(crm.Target("홍길동", "0", seg, date(2026, 12, 30)), settings, TODAY, i)
            assert text.startswith("(광고) B-Move Gym") and "수신거부" in text
            assert "{" not in text and "1개월 추가 혜택" in text


def test_payload(settings):
    settings.update(button_name="예약", button_url="https://example.com")
    m = crm.build_messages([crm.Target("홍", "01000000001", crm.MISS, text="안녕")], settings, "PF")[0]
    body = m.model_dump(exclude_none=True, by_alias=True)
    assert body["to"] == "01000000001" and body["text"] == "안녕"
    assert body["kakaoOptions"]["pfId"] == "PF"
    assert body["kakaoOptions"]["bms"] == {
        "targeting": "I", "chatBubbleType": "TEXT", "adult": False,
        "buttons": [{"linkType": "WL", "name": "예약", "linkMobile": "https://example.com",
                     "linkPc": "https://example.com"}]}


def targets():
    return [crm.Target("가", "01000000001", crm.MISS), crm.Target("나", "01000000002", crm.LAPSED)]


def test_send_once_and_failed_can_retry(settings, tmp_path):
    h = crm.History(tmp_path / "h.db")
    s = Service(failed=["01000000002"])
    assert crm.send(targets(), settings, "PF", s, h, NOW) == {"accepted": 1, "failed": 1, "group_id": "G1"}
    s2 = Service()
    crm.send(targets(), settings, "PF", s2, h, NOW.replace(minute=5))
    assert [m.to for m in s2.sent] == ["01000000002"]


@pytest.mark.parametrize("error, resend", [
    (Exception("InvalidApiKey", "x"), 2),
    (httpx.ConnectError("x"), 2),
    (httpx.ReadTimeout("x"), 0),
    (Exception("UnknownError", "500"), 0),
])
def test_uncertain_errors_never_resend(settings, tmp_path, error, resend):
    h = crm.History(tmp_path / "h.db")
    with pytest.raises(type(error)):
        crm.send(targets(), settings, "PF", Service(error), h, NOW)
    s = Service()
    crm.send(targets(), settings, "PF", s, h, NOW.replace(minute=5))
    assert len(s.sent) == resend


def test_blocks_night_expired_event_and_empty_event(settings, tmp_path):
    h, s = crm.History(tmp_path / "h.db"), Service()
    with pytest.raises(ValueError, match="사이에만"):
        crm.send(targets(), settings, "PF", s, h, NOW.replace(hour=21))
    settings["event_end"] = "2026-12-22"
    with pytest.raises(ValueError, match="종료일"):
        crm.send(targets(), settings, "PF", s, h, NOW)
    settings["event_end"] = ""
    settings["events"][crm.MISS] = ""
    with pytest.raises(ValueError, match="비어"):
        crm.send(targets(), settings, "PF", s, h, NOW)
    assert s.sent == []


def test_auto_send(settings, tmp_path, monkeypatch, capsys):
    for name, file in [("MEMBERS_PATH", "m.xlsx"), ("SETTINGS_PATH", "s.json"), ("HISTORY_PATH", "h.db")]:
        monkeypatch.setattr(crm, name, tmp_path / file)
    monkeypatch.setattr(crm, "load_settings", lambda: settings)
    monkeypatch.setattr(crm.History.__init__, "__defaults__", (tmp_path / "h.db",))
    members(["연장", "010-0000-0003", "", "2026-12-30", "Y", ""]).to_excel(tmp_path / "m.xlsx", index=False)
    service = Service()
    monkeypatch.setattr("solapi.SolapiMessageService", lambda k, s: service)
    for k in ["SOLAPI_API_KEY", "SOLAPI_API_SECRET", "KAKAO_PF_ID"]:
        monkeypatch.setenv(k, "x")
    assert auto_send.main([], NOW) == 0
    assert service.sent == [] and "미리보기" in capsys.readouterr().out
    assert auto_send.main(["--send"], NOW) == 0
    assert auto_send.main(["--send"], NOW.replace(minute=9)) == 0
    assert len(service.sent) == 1
