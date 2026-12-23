"""회원 분류 · 문구 만들기 · 카카오톡 발송. 화면(pages/)과 자동 실행(auto_send.py)이 같이 쓴다."""
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

KST = ZoneInfo("Asia/Seoul")
DATA_DIR = Path(__file__).parent / "data"  # 회원 정보가 들어가므로 git에 올리지 않는다
MEMBERS_PATH = DATA_DIR / "members.xlsx"
SETTINGS_PATH = DATA_DIR / "settings.json"
HISTORY_PATH = DATA_DIR / "history.db"

MISS, LAPSED, RENEWAL = "미스자", "이탈자", "재등록 예상자"
SEGMENTS = [MISS, LAPSED, RENEWAL]

KAKAO, SMS, DIRECT = "카톡", "문자", "직접"  # 직접: 매니저가 개인 카톡에 붙여넣어 보냄
KAKAO_THEN_SMS, KAKAO_ONLY, SMS_ONLY = "카톡 먼저, 못 받은 분은 문자", "카톡만", "문자만"
MODES = [KAKAO_THEN_SMS, KAKAO_ONLY, SMS_ONLY]

REQUIRED_COLUMNS = ["이름", "전화번호", "상담일", "만료일", "마케팅동의", "수신거부"]
YES = {"y", "yes", "o", "ㅇ", "예", "네", "동의", "true", "1", "거부"}

# 광고성 카카오톡은 20:50~08:00 발송이 제한된다. 여유를 두고 막는다.
SEND_FROM, SEND_UNTIL = time(9, 0), time(20, 30)
MAX_TEXT = 1300        # 카톡: 글자 수
MAX_SMS_BYTES = 2000   # 장문 문자: 바이트 수
FALLBACK_DAYS = 3      # 카톡이 실패한 지 이 기간 안에만 문자로 다시 보낸다

DEFAULT_SETTINGS = {
    "gym_name": "B-Move Gym",
    "mode": KAKAO_THEN_SMS,
    "sender": "",                    # 솔라피에 등록한 발신번호
    "opt_out_number": "080-500-4233",  # 솔라피 공용 무료수신거부 번호
    "renewal_days": 14,       # 만료 며칠 전부터 재등록 예상자로 볼지
    "lapsed_max_days": 180,   # 만료 후 며칠까지 이탈자로 볼지
    "miss_min_days": 2,       # 상담 후 며칠 지나야 보낼지
    "miss_max_days": 90,
    "cooldown_days": 30,      # 한 사람에게 다시 보내기까지 최소 간격
    "daily_limit": 50,        # 한 번 실행할 때 최대 발송 인원
    "button_name": "",
    "button_url": "",
    "event_end": "",          # YYYY-MM-DD, 지나면 발송하지 않는다
    "events": {s: "" for s in SEGMENTS},
    "templates": {
        MISS: [
            "{이름}님 안녕하세요, {헬스장}이에요 😊\n지난번에 상담 받으시고 고민 중이신가 해서 연락드렸어요.\n\n마침 {이벤트} 진행 중이라 {이름}님 생각이 나더라고요.\n혹시 망설여지는 부분 있으시면 편하게 물어보세요!",
            "{이름}님, {헬스장}입니다!\n운동은 혹시 시작하셨어요?\n\n아직이시면 지금 {이벤트} 하고 있어서 알려드리려고요.\n구경만 하러 오셔도 괜찮아요 ㅎㅎ",
        ],
        LAPSED: [
            "{이름}님 오랜만이에요, {헬스장}이에요 😊\n요즘 운동은 어떻게 하고 계세요?\n\n다시 오시는 분들께 {이벤트} 드리고 있어서 {이름}님께도 알려드려요.\n오랜만이라 걱정되시면 가볍게 다시 시작할 수 있게 도와드릴게요!",
            "{이름}님, 잘 지내셨어요? {헬스장}입니다.\n쉬다가 다시 시작하는 게 제일 어렵잖아요 ㅎㅎ\n\n이번에 {이벤트} 준비했으니 생각 있으시면 편하게 들러주세요!",
        ],
        RENEWAL: [
            "{이름}님 안녕하세요, {헬스장}이에요!\n회원권이 {만료일}까지라 미리 말씀드려요 😊\n\n지금 연장하시면 {이벤트} 받으실 수 있어요.\n궁금한 점 있으시면 편하게 말씀해 주세요!",
            "{이름}님, {헬스장}입니다 ㅎㅎ\n벌써 회원권이 {남은기간} 남았더라고요.\n\n이어서 운동하실 분들께 {이벤트} 드리고 있어요.\n연장 생각 있으시면 운동 오실 때 말씀 주세요!",
        ],
    },
}
PLACEHOLDERS = {"이름", "헬스장", "이벤트", "만료일", "남은기간"}


@dataclass
class Target:
    name: str
    phone: str
    segment: str
    expiry: date | None = None
    text: str = ""


# ---------- 설정 ----------
def load_settings(path=SETTINGS_PATH):
    settings = json.loads(json.dumps(DEFAULT_SETTINGS))
    if Path(path).exists():
        settings.update(json.loads(Path(path).read_text(encoding="utf-8")))
    return settings


def save_settings(settings, path=SETTINGS_PATH):
    Path(path).parent.mkdir(exist_ok=True)
    Path(path).write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- 명단 ----------
def clean_phone(value):
    digits = re.sub(r"\D", "", re.sub(r"\.0$", "", str(value).strip()))
    if digits.startswith("82"):
        digits = "0" + digits[2:].lstrip("0")
    if len(digits) == 10 and digits.startswith("10"):  # 엑셀이 맨 앞 0을 지운 경우
        digits = "0" + digits
    return digits if re.fullmatch(r"010\d{8}", digits) else None


def parse_date(value):
    """빈칸은 None, 읽을 수 없는 날짜는 ValueError."""
    value = str(value).strip()
    if not value:
        return None
    m = re.match(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})(?!\d)", value) or re.fullmatch(r"(\d{4})(\d\d)(\d\d)", value)
    if not m:
        raise ValueError(value)
    return date(*map(int, m.groups()))


def is_yes(value):
    return str(value).strip().lower() in YES


def read_members(source, filename):
    if str(filename).lower().endswith(".csv"):
        raw = source.read() if hasattr(source, "read") else Path(source).read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp949")
        from io import StringIO
        df = pd.read_csv(StringIO(text), dtype=str)
    else:
        df = pd.read_excel(source, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"명단에 필요한 열이 없습니다: {', '.join(missing)}")
    return df[REQUIRED_COLUMNS].fillna("")


def classify(df, settings, today):
    """(발송 대상, 제외 목록)을 돌려준다. 같은 번호의 여러 줄은 한 사람으로 본다."""
    people, skipped = {}, []
    for row in df.to_dict("records"):
        name = row["이름"].strip()
        phone = clean_phone(row["전화번호"])
        if not phone or not name:
            skipped.append((name, "이름 또는 휴대폰 번호 확인 필요"))
            continue
        people.setdefault(phone, []).append(row)

    targets = []
    for phone, rows in people.items():
        name = rows[-1]["이름"].strip()
        # 적힌 내용이 있는데 뜻이 불분명하면 거부로 본다
        if any(r["수신거부"].strip().lower() not in {"", "n", "no", "x", "아니오", "false", "0"} for r in rows):
            skipped.append((name, "수신거부"))
            continue
        try:
            dated = [(parse_date(r["만료일"]), parse_date(r["상담일"]), r) for r in rows]
        except ValueError as e:
            skipped.append((name, f"날짜를 읽을 수 없음: {e}"))
            continue
        # 재등록한 회원의 옛 회원권 줄 때문에 이탈자로 잡히지 않도록 가장 늦은 만료일을 쓴다
        expiry, consult, latest = max(dated, key=lambda d: (d[0] or date.min, d[1] or date.min))
        name = latest["이름"].strip()
        segment = None
        if expiry:
            left = (expiry - today).days
            if 0 <= left <= settings["renewal_days"]:
                segment = RENEWAL
            elif -settings["lapsed_max_days"] <= left < 0:
                segment = LAPSED
        elif consult and settings["miss_min_days"] <= (today - consult).days <= settings["miss_max_days"]:
            segment = MISS
        if not segment:
            continue
        if not is_yes(latest["마케팅동의"]):
            skipped.append((name, "마케팅 수신동의 없음"))
            continue
        targets.append(Target(name, phone, segment, expiry))
    return targets, skipped


# ---------- 문구 ----------
def template_error(template):
    unknown = set(re.findall(r"\{([^{}]*)\}", template)) - PLACEHOLDERS
    if unknown:
        return f"알 수 없는 빈칸: {', '.join(sorted(unknown))}"
    if "{이벤트}" not in template:
        return "{이벤트}가 빠져 있습니다"
    return None


def render(target, settings, today, variant=0, channel=KAKAO):
    templates = settings["templates"][target.segment]
    template = templates[variant % len(templates)]
    left = (target.expiry - today).days if target.expiry else 0
    values = {
        "이름": target.name,
        "헬스장": settings["gym_name"],
        "이벤트": settings["events"][target.segment].strip(),
        "만료일": f"{target.expiry.month}월 {target.expiry.day}일" if target.expiry else "",
        "남은기간": f"{left}일" if left else "오늘 하루",
    }
    body = re.sub(r"\{([^{}]*)\}", lambda m: values[m.group(1)], template)
    # 광고 표기와 수신거부 안내는 법적 의무라 문구 편집과 상관없이 항상 붙인다
    if channel == KAKAO:
        return f"(광고) {settings['gym_name']}\n\n{body}\n\n수신거부: 채널 홈에서 채널 차단"
    if settings["button_url"]:
        body += f"\n\n{settings['button_name']}: {settings['button_url']}"
    if channel == DIRECT:
        return f"(광고) {settings['gym_name']}\n\n{body}\n\n수신거부: 원치 않으시면 이 대화에 '거부'라고 답해주세요"
    text = (f"(광고) {settings['gym_name']}\n\n{body}\n\n"
            f"문의 {settings['sender']}\n무료수신거부 {settings['opt_out_number']}")
    # 문자는 이모지를 표시하지 못한다
    text = text.encode("cp949", "ignore").decode("cp949")
    return "\n".join(line.rstrip() for line in text.split("\n"))


def length_error(text, channel):
    if channel == KAKAO and len(text) > MAX_TEXT:
        return f"카톡 문구가 {MAX_TEXT}자를 넘습니다."
    if channel == SMS and len(text.encode("cp949")) > MAX_SMS_BYTES:
        return f"문자 문구가 {MAX_SMS_BYTES}바이트(한글 약 1,000자)를 넘습니다."
    return None


def settings_error(settings, today, segments):
    if settings["event_end"] and today > date.fromisoformat(settings["event_end"]):
        return "이벤트 종료일이 지났습니다. 이벤트 내용을 새로 저장해 주세요."
    for s in segments:
        if not settings["events"].get(s, "").strip():
            return f"{s}에게 보낼 이벤트 내용이 비어 있습니다."
        if not settings["templates"].get(s):
            return f"{s} 문구가 없습니다."
        for t in settings["templates"][s]:
            if err := template_error(t):
                return f"{s} 문구 오류: {err}"
    if bool(settings["button_name"]) != bool(settings["button_url"]):
        return "버튼 이름과 버튼 링크는 둘 다 넣거나 둘 다 비워야 합니다."
    if settings["mode"] != KAKAO_ONLY:
        if not re.fullmatch(r"\d{8,11}", re.sub(r"[\s-]", "", settings["sender"])):
            return "문자를 보내려면 솔라피에 등록한 발신번호가 필요합니다. (카톡만 쓰려면 발송 방법을 '카톡만'으로)"
        if not re.fullmatch(r"080\d{7,8}", re.sub(r"[\s-]", "", settings["opt_out_number"])):
            return "무료수신거부 번호는 080 번호여야 합니다."
    return None


# ---------- 발송 기록 ----------
# 상태: 확인필요(결과 모름) → 접수 → 도착
#       실패(나가지 않음, 다시 보내도 됨) / 카톡실패(문자로 다시 보낼 대상) / 문자실패
#       직접발송(매니저가 개인 카톡으로 보냈다고 표시)
#       차단추정(전에는 카톡을 받았는데 이제 못 받음. 수신거부로 보고 다시 보내지 않음)
class History:
    """보내기 '전에' 기록해서, 중간에 꺼지거나 두 번 눌러도 같은 사람에게 또 가지 않게 한다."""

    def __init__(self, path=None):
        path = Path(path or HISTORY_PATH)
        path.parent.mkdir(exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS sends (id INTEGER PRIMARY KEY, phone TEXT, segment TEXT,"
            " sent_at TEXT, status TEXT, group_id TEXT, channel TEXT DEFAULT '카톡')"
        )
        if "channel" not in [c[1] for c in self.db.execute("PRAGMA table_info(sends)")]:
            self.db.execute("ALTER TABLE sends ADD COLUMN channel TEXT DEFAULT '카톡'")

    def filter_new(self, targets, now, cooldown_days):
        since = (now - timedelta(days=cooldown_days)).isoformat()
        recent = {p for (p,) in self.db.execute(
            "SELECT phone FROM sends WHERE status = '차단추정' OR (status != '실패' AND sent_at > ?)", (since,))}
        return [t for t in targets if t.phone not in recent]

    def filter_fallback(self, targets, now):
        """카톡을 못 받아서 문자로 보낼 사람만 남긴다."""
        since = (now - timedelta(days=FALLBACK_DAYS)).isoformat()
        phones = {p for (p,) in self.db.execute(
            "SELECT phone FROM sends WHERE status = '카톡실패' AND sent_at > ?", (since,))}
        return [t for t in targets if t.phone in phones]

    def reserve(self, targets, now, cooldown_days, channel=KAKAO, fallback=False):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if fallback:
                fresh = self.filter_fallback(targets, now)
                self.db.executemany(
                    "UPDATE sends SET status = '확인필요', channel = ?, sent_at = ?, group_id = NULL"
                    " WHERE phone = ? AND status = '카톡실패'",
                    [(channel, now.isoformat(), t.phone) for t in fresh])
            else:
                fresh = self.filter_new(targets, now, cooldown_days)
                self.db.executemany(
                    "INSERT INTO sends (phone, segment, sent_at, status, channel) VALUES (?, ?, ?, '확인필요', ?)",
                    [(t.phone, t.segment, now.isoformat(), channel) for t in fresh])
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return fresh

    def finish(self, phones, now, status, group_id=""):
        self.db.executemany(
            "UPDATE sends SET status = ?, group_id = ? WHERE phone = ? AND sent_at = ?",
            [(status, group_id, p, now.isoformat()) for p in phones])

    def mark_direct(self, target, now, cooldown_days):
        """직접 보냈다고 표시한다. 이후 자동 발송에서도 재발송 간격만큼 빠진다."""
        fallback = bool(self.filter_fallback([target], now))
        if self.reserve([target], now, cooldown_days, DIRECT, fallback):
            self.finish([target.phone], now, "직접발송")

    def undo_direct(self, phone):
        self.db.execute(
            "UPDATE sends SET status = '실패' WHERE id ="
            " (SELECT MAX(id) FROM sends WHERE phone = ? AND status = '직접발송')", (phone,))

    def refresh(self, service, now):
        """접수된 메시지가 실제로 도착했는지 솔라피에서 확인하고, 아직 대기 중인 수를 돌려준다."""
        since = (now - timedelta(days=7)).isoformat()
        groups = self.db.execute(
            "SELECT DISTINCT group_id FROM sends WHERE status = '접수' AND sent_at > ?", (since,)).fetchall()
        for (group_id,) in groups:
            codes = fetch_status_codes(service, group_id)
            waiting = self.db.execute(
                "SELECT id, phone, channel FROM sends WHERE status = '접수' AND group_id = ?", (group_id,)).fetchall()
            for row_id, phone, channel in waiting:
                status = self._final_status(codes.get(phone), phone, channel)
                if status:
                    self.db.execute("UPDATE sends SET status = ? WHERE id = ?", (status, row_id))
        return self.db.execute(
            "SELECT COUNT(*) FROM sends WHERE status = '접수' AND channel = ? AND sent_at > ?",
            (KAKAO, since)).fetchone()[0]

    def _final_status(self, code, phone, channel):
        if not code or code in {"2000", "3000"}:  # 접수됨, 결과 대기
            return None
        if code == "4000":
            return "도착"
        if channel == SMS:
            return "문자실패"
        if not code.startswith("3"):  # 받는 분이 아니라 계정·설정 문제
            return "실패"
        received_before = self.db.execute(
            "SELECT 1 FROM sends WHERE phone = ? AND channel = ? AND status = '도착'", (phone, KAKAO)).fetchone()
        return "차단추정" if received_before else "카톡실패"

    def summary(self, limit=10):
        return self.db.execute(
            "SELECT sent_at, channel, status, COUNT(*) FROM sends GROUP BY 1, 2, 3 ORDER BY 1 DESC LIMIT ?",
            (limit * 4,)).fetchall()

    def variant(self, phone):
        """지난번과 다른 문구가 나가도록 지금까지 보낸 횟수를 쓴다."""
        return self.db.execute(
            "SELECT COUNT(*) FROM sends WHERE phone = ? AND status != '실패'", (phone,)).fetchone()[0]


# ---------- 발송 ----------
def in_send_window(now):
    return SEND_FROM <= now.astimezone(KST).time() <= SEND_UNTIL


def fetch_status_codes(service, group_id):
    from solapi.model.request.messages.get_messages import GetMessagesRequest

    codes, start_key = {}, None
    while True:
        query = {"group_id": group_id, "limit": 100}
        if start_key:
            query["start_key"] = start_key
        page = service.get_messages(GetMessagesRequest(**query))
        codes.update({m.to: m.status_code for m in page.message_list.values()})
        if not page.next_key or page.next_key == start_key:
            return codes
        start_key = page.next_key


def build_messages(targets, settings, pf_id, channel=KAKAO):
    from solapi.model import KakaoOption, MessageType, RequestMessage

    if channel == SMS:
        # 광고 문자는 제목과 본문 모두 (광고)로 시작해야 한다. 제목은 40바이트까지.
        subject = f"(광고) {settings['gym_name']}".encode("cp949", "ignore")[:40].decode("cp949", "ignore")
        sender = re.sub(r"\D", "", settings["sender"])
        return [RequestMessage(from_=sender, to=t.phone, text=t.text, subject=subject, type=MessageType.LMS)
                for t in targets]

    bms = {"targeting": "I", "chatBubbleType": "TEXT", "adult": False}
    if settings["button_url"]:
        bms["buttons"] = [{"linkType": "WL", "name": settings["button_name"],
                           "linkMobile": settings["button_url"], "linkPc": settings["button_url"]}]
    option = KakaoOption.model_validate({"pfId": pf_id, "disableSms": True, "bms": bms})
    return [RequestMessage(to=t.phone, text=t.text, kakao_options=option) for t in targets]


def _definitely_not_sent(error):
    from solapi.error.MessageNotReceiveError import MessageNotReceivedError

    if isinstance(error, (MessageNotReceivedError, httpx.ConnectError)):
        return True
    # SDK는 요청이 거절되면(4xx) Exception(코드, 설명)을, 서버 오류면 "UnknownError"를 던진다
    return type(error) is Exception and len(error.args) == 2 and error.args[0] != "UnknownError"


def send(targets, settings, pf_id, service, history, now, channel=KAKAO, fallback=False):
    """fallback=True면 카톡을 못 받은 분에게만 보낸다.
    접수 결과를 {'accepted', 'failed', 'group_id'}로 돌려준다. 접수는 '도착'과 다르다."""
    if not in_send_window(now):
        raise ValueError(f"광고는 {SEND_FROM:%H:%M}~{SEND_UNTIL:%H:%M} 사이에만 보낼 수 있습니다.")
    today = now.astimezone(KST).date()
    if err := settings_error(settings, today, {t.segment for t in targets}):
        raise ValueError(err)
    if fallback:
        fresh = history.filter_fallback(targets, now)
    else:
        fresh = history.filter_new(targets, now, settings["cooldown_days"])
    fresh = fresh[: settings["daily_limit"]]
    for t in fresh:
        t.text = render(t, settings, today, history.variant(t.phone), channel)
        if err := length_error(t.text, channel):
            raise ValueError(f"{t.segment}: {err}")
    messages = build_messages(fresh, settings, pf_id, channel)
    reserved = {t.phone for t in history.reserve(fresh, now, settings["cooldown_days"], channel, fallback)}
    messages = [m for m in messages if m.to in reserved]
    if not messages:
        return {"accepted": 0, "failed": 0, "group_id": ""}
    try:
        response = service.send(messages)
    except Exception as e:
        if _definitely_not_sent(e):
            history.finish(reserved, now, "카톡실패" if fallback else "실패")
        # 그 외에는 실제로 나갔을 수도 있으므로 '확인필요'로 남겨 재발송을 막는다
        raise
    group_id = response.group_info.group_id
    failed = {f.to for f in response.failed_message_list or []} & reserved
    history.finish(reserved - failed, now, "접수", group_id)
    history.finish(failed, now, "문자실패" if channel == SMS else "실패", group_id)
    return {"accepted": len(reserved - failed), "failed": len(failed), "group_id": group_id}
