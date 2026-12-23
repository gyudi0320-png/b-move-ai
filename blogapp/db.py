"""SQLite 저장소: 사용자, 설정(API 키), 키워드 기록, 블로그 글."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(os.environ.get("BLOGAPP_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA_DIR / "blogapp.db"

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',      -- admin | member
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS keyword_searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    seed TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    keyword TEXT NOT NULL,
    title TEXT NOT NULL,
    content_json TEXT NOT NULL,              -- 구조화된 글 (render.py 참고)
    images_json TEXT NOT NULL DEFAULT '[]',  -- [{"slot": int, "path": str, "prompt": str}]
    status TEXT NOT NULL DEFAULT 'draft',    -- draft | ready | uploaded
    naver_url TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


# ---------- settings ----------
def get_setting(key: str, default: str = "") -> str:
    with connect() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


# ---------- users ----------
def count_users() -> int:
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username: str, display_name: str, password_hash: str, role: str = "member") -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO users(username, display_name, password_hash, role, created_at) VALUES(?,?,?,?,?)",
            (username, display_name, password_hash, role, now()),
        )
        return cur.lastrowid


def get_user_by_username(username: str):
    with connect() as c:
        return c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def get_user(user_id: int):
    with connect() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def list_users():
    with connect() as c:
        return c.execute("SELECT * FROM users ORDER BY id").fetchall()


def update_user(user_id: int, **fields) -> None:
    allowed = {"display_name", "password_hash", "role", "active"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if not sets:
        return
    cols = ", ".join(f"{k}=?" for k in sets)
    with connect() as c:
        c.execute(f"UPDATE users SET {cols} WHERE id=?", (*sets.values(), user_id))


# ---------- keyword history ----------
def save_keyword_search(user_id: int, seed: str, result: list[dict]) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO keyword_searches(user_id, seed, result_json, created_at) VALUES(?,?,?,?)",
            (user_id, seed, json.dumps(result, ensure_ascii=False), now()),
        )


def recent_keyword_searches(limit: int = 20):
    with connect() as c:
        return c.execute(
            """SELECT k.*, u.display_name FROM keyword_searches k
               JOIN users u ON u.id = k.user_id ORDER BY k.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()


# ---------- posts ----------
def create_post(user_id: int, keyword: str, title: str, content: dict) -> int:
    ts = now()
    with connect() as c:
        cur = c.execute(
            """INSERT INTO posts(user_id, keyword, title, content_json, created_at, updated_at)
               VALUES(?,?,?,?,?,?)""",
            (user_id, keyword, title, json.dumps(content, ensure_ascii=False), ts, ts),
        )
        return cur.lastrowid


def get_post(post_id: int):
    with connect() as c:
        return c.execute(
            "SELECT p.*, u.display_name FROM posts p JOIN users u ON u.id=p.user_id WHERE p.id=?",
            (post_id,),
        ).fetchone()


def list_posts(user_id: int | None = None, status: str | None = None):
    q = "SELECT p.*, u.display_name FROM posts p JOIN users u ON u.id=p.user_id WHERE 1=1"
    args: list = []
    if user_id is not None:
        q += " AND p.user_id=?"
        args.append(user_id)
    if status:
        q += " AND p.status=?"
        args.append(status)
    q += " ORDER BY p.updated_at DESC"
    with connect() as c:
        return c.execute(q, args).fetchall()


def update_post(post_id: int, **fields) -> None:
    allowed = {"title", "content_json", "images_json", "status", "naver_url", "keyword"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if not sets:
        return
    sets["updated_at"] = now()
    cols = ", ".join(f"{k}=?" for k in sets)
    with connect() as c:
        c.execute(f"UPDATE posts SET {cols} WHERE id=?", (*sets.values(), post_id))


def delete_post(post_id: int) -> None:
    with connect() as c:
        c.execute("DELETE FROM posts WHERE id=?", (post_id,))


# ---------- usage ----------
def log_usage(user_id: int | None, action: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO usage_log(user_id, action, created_at) VALUES(?,?,?)", (user_id, action, now()))


def usage_summary(days: int = 30):
    with connect() as c:
        return c.execute(
            """SELECT u.display_name, l.action, COUNT(*) AS cnt FROM usage_log l
               LEFT JOIN users u ON u.id=l.user_id
               WHERE l.created_at >= datetime('now', 'localtime', ?)
               GROUP BY u.display_name, l.action ORDER BY u.display_name, cnt DESC""",
            (f"-{days} days",),
        ).fetchall()
