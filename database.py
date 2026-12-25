import sqlite3
import os
from datetime import datetime

DB_FILE = os.path.join(os.path.dirname(__file__), "bot_database.db")

def get_connection():
    if os.getenv("VERCEL") or os.getenv("REMINDER_DATABASE_URL"):
        import psycopg
        from psycopg.rows import dict_row

        class Connection(psycopg.Connection):
            def execute(self, query, params=None, **kwargs):
                return super().execute(query.replace("?", "%s"), params, **kwargs)

        return Connection.connect(os.environ["REMINDER_DATABASE_URL"], row_factory=dict_row,
                                  prepare_threshold=None, connect_timeout=8, sslmode="require")

    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id BIGINT PRIMARY KEY,
                name TEXT,
                username TEXT,
                session_cookie TEXT,
                xsrf_token TEXT,
                cf_clearance TEXT,
                user_agent TEXT,
                last_task_count INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                role TEXT DEFAULT 'subscriber',
                account_mode TEXT NOT NULL DEFAULT 'shared',
                created_at TEXT,
                updated_at TEXT
            )
        """)
        conn.execute("""CREATE TABLE IF NOT EXISTS wa_links (
            chat_id BIGINT PRIMARY KEY REFERENCES users(chat_id) ON DELETE CASCADE,
            phone TEXT UNIQUE, code TEXT UNIQUE, expires BIGINT, last_in BIGINT DEFAULT 0)""")
        conn.execute("CREATE TABLE IF NOT EXISTS wa_seen (message_hash TEXT PRIMARY KEY, expires BIGINT)")
        if not isinstance(conn, sqlite3.Connection):
            conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS account_mode TEXT NOT NULL DEFAULT 'shared'")
            conn.execute("CREATE TABLE IF NOT EXISTS reminder_state (id INTEGER PRIMARY KEY, data TEXT)")
            conn.execute("INSERT INTO reminder_state VALUES (1, '{}') ON CONFLICT DO NOTHING")
            return
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(users)")
        cols = [c[1] for c in cursor.fetchall()]
        if "role" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'subscriber'")
        if 'account_mode' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN account_mode TEXT NOT NULL DEFAULT 'shared'")
        conn.commit()

def register_subscriber(chat_id: int, name: str, username: str, personal: bool = False):
    """Mendaftarkan teman sebagai subscriber otomatis tanpa perlu login atau cari cookie"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO users (chat_id, name, username, is_active, role, account_mode, created_at, updated_at)
            VALUES (?, ?, ?, 1, 'subscriber', ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                name = excluded.name,
                username = excluded.username,
                is_active = 1,
                account_mode = CASE WHEN excluded.account_mode = 'personal' THEN 'personal' ELSE users.account_mode END,
                updated_at = excluded.updated_at
        """, (chat_id, name, username, 'personal' if personal else 'shared', now, now))
        conn.commit()

def save_or_update_user(chat_id: int, name: str, username: str, session: str, xsrf: str, cf_clearance: str = "", user_agent: str = "", role: str = "member"):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO users (chat_id, name, username, session_cookie, xsrf_token, cf_clearance, user_agent, is_active, role, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                name = excluded.name,
                username = excluded.username,
                session_cookie = excluded.session_cookie,
                xsrf_token = excluded.xsrf_token,
                cf_clearance = excluded.cf_clearance,
                user_agent = CASE WHEN excluded.user_agent != '' THEN excluded.user_agent ELSE users.user_agent END,
                is_active = 1,
                role = excluded.role,
                updated_at = excluded.updated_at
        """, (chat_id, name, username, session, xsrf, cf_clearance, user_agent, role, now, now))
        conn.commit()

def get_user(chat_id: int):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone()
        return dict(row) if row else None

def get_admin_user():
    """Mengambil user admin/pemantau utama yang memiliki cookie sesi aktif"""
    admin = get_user(int(os.getenv("TELEGRAM_CHAT_ID") or 0))
    return admin if admin and admin.get("session_cookie") else None

def get_all_subscribers():
    """Mengambil semua teman yang aktif menerima notifikasi pengingat"""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM users WHERE is_active = 1").fetchall()
        return [dict(r) for r in rows]

def get_all_active_users_with_cookie():
    """Mengambil semua user yang punya cookie sesi pribadi"""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM users WHERE is_active = 1 AND session_cookie IS NOT NULL AND session_cookie != ''").fetchall()
        return [dict(r) for r in rows]

def update_user_cookies(chat_id: int, session: str, xsrf: str = ""):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        if xsrf:
            conn.execute("UPDATE users SET session_cookie = ?, xsrf_token = ?, updated_at = ? WHERE chat_id = ?", (session, xsrf, now, chat_id))
        else:
            conn.execute("UPDATE users SET session_cookie = ?, updated_at = ? WHERE chat_id = ?", (session, now, chat_id))
        conn.commit()

def update_last_task_count(chat_id: int, count: int):
    with get_connection() as conn:
        conn.execute("UPDATE users SET last_task_count = ? WHERE chat_id = ?", (count, chat_id))
        conn.commit()

def set_user_status(chat_id: int, is_active: bool):
    with get_connection() as conn:
        conn.execute("UPDATE users SET is_active = ? WHERE chat_id = ?", (1 if is_active else 0, chat_id))
        conn.commit()

def delete_user(chat_id: int):
    with get_connection() as conn:
        conn.execute("DELETE FROM wa_links WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM users WHERE chat_id = ?", (chat_id,))
        conn.commit()

def get_user_count():
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) as total FROM users").fetchone()
        return row["total"] if row else 0

def set_user_role(chat_id: int, role: str):
    """Ubah role pengguna: admin / co-admin / custom / subscriber"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET role = ?, updated_at = ? WHERE chat_id = ?",
            (role, now, chat_id)
        )
        conn.commit()
