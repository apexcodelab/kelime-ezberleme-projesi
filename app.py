
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
6 Sefer Tekrar Prensibi İçeren Kelime Ezberleme Oyunu
Standart kütüphane ile çalışan mini web uygulaması.

Çalıştırma:
    python app.py
Sonra tarayıcıda:
    http://127.0.0.1:8000

Demo kullanıcı:
    Kullanıcı adı: demo
    Şifre: demo123
"""

from __future__ import annotations

import hashlib
import hmac
import html
import io
import json
import mimetypes
import os
import random
import secrets
import shutil
import sqlite3
import string
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs, quote, unquote, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from email.parser import BytesParser
from email.policy import default as email_policy

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR = STATIC_DIR / "uploads"
GENERATED_DIR = STATIC_DIR / "generated"
DB_PATH = DATA_DIR / "app.db"

REVIEW_INTERVALS_DAYS = [1, 7, 30, 90, 180, 365]
DEFAULT_PORT = 8000
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


class UploadedFile:
    def __init__(self, filename: str, content: bytes) -> None:
        self.filename = filename
        self.file = io.BytesIO(content)

DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
GENERATED_DIR.mkdir(parents=True, exist_ok=True)


def db() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def today_iso() -> str:
    return date.today().isoformat()


def add_days(day_text: str, days: int) -> str:
    base = date.fromisoformat(day_text)
    return (base + timedelta(days=days)).isoformat()


def html_escape(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def slugify_filename(filename: str) -> str:
    name = Path(filename).name
    allowed = string.ascii_letters + string.digits + "-_."
    clean = "".join(ch if ch in allowed else "_" for ch in name)
    return clean or "file"


def password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, salt, digest_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    expected = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), 120_000).hex()
    return hmac.compare_digest(expected, digest_hex)


def init_db() -> None:
    with db() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                new_word_count INTEGER NOT NULL DEFAULT 10,
                demo_today TEXT,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS words (
                word_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                eng_word_name TEXT NOT NULL,
                tur_word_name TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'Genel',
                difficulty INTEGER NOT NULL DEFAULT 1,
                picture TEXT,
                audio_path TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS word_samples (
                sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
                word_id INTEGER NOT NULL,
                sample TEXT NOT NULL,
                FOREIGN KEY(word_id) REFERENCES words(word_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_progress (
                progress_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                word_id INTEGER NOT NULL,
                correct_streak INTEGER NOT NULL DEFAULT 0,
                next_due_date TEXT,
                learned INTEGER NOT NULL DEFAULT 0,
                last_answered_at TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, word_id),
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                FOREIGN KEY(word_id) REFERENCES words(word_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                word_id INTEGER NOT NULL,
                answer TEXT,
                correct INTEGER NOT NULL,
                attempted_at TEXT NOT NULL,
                streak_after INTEGER NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                FOREIGN KEY(word_id) REFERENCES words(word_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS word_chain_stories (
                story_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                words_json TEXT NOT NULL,
                story TEXT NOT NULL,
                summary TEXT NOT NULL,
                image_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );
            """
        )
    create_demo_user()


def create_user(username: str, password: str, email: str = "") -> int:
    with db() as con:
        cur = con.execute(
            "INSERT INTO users(username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (username.strip(), email.strip(), password_hash(password), now_iso()),
        )
        user_id = int(cur.lastrowid)
        con.execute("INSERT INTO user_settings(user_id, new_word_count) VALUES (?, 10)", (user_id,))
    return user_id


def create_demo_user() -> None:
    with db() as con:
        row = con.execute("SELECT user_id FROM users WHERE username = ?", ("demo",)).fetchone()
    if row:
        return
    user_id = create_user("demo", "demo123", "demo@example.com")
    seed_demo_words(user_id)


def seed_demo_words(user_id: int) -> None:
    sample_words = [
        ("brain", "beyin", "Sağlık", 2, ["The brain controls the body.", "A healthy brain learns quickly."]),
        ("night", "gece", "Günlük Yaşam", 1, ["The stars shine at night.", "I read a book at night."]),
        ("tiger", "kaplan", "Hayvanlar", 2, ["The tiger runs fast.", "A tiger has orange fur."]),
        ("robin", "ardıç kuşu", "Hayvanlar", 2, ["A robin sings in the morning.", "The robin found a safe path."]),
        ("noble", "soylu", "Sıfatlar", 3, ["He made a noble choice.", "A noble person helps others."]),
        ("river", "nehir", "Doğa", 1, ["The river flows to the sea.", "We walked near the river."]),
        ("castle", "kale", "Tarih", 2, ["The old castle is on the hill.", "They visited a castle in Europe."]),
        ("engine", "motor", "Teknoloji", 3, ["The engine needs fuel.", "This car has a powerful engine."]),
        ("forest", "orman", "Doğa", 1, ["The forest is very quiet.", "Many animals live in the forest."]),
        ("future", "gelecek", "Genel", 2, ["The future is shaped by choices.", "We planned for the future."]),
        ("market", "pazar", "Günlük Yaşam", 1, ["She bought apples at the market.", "The market opens early."]),
        ("planet", "gezegen", "Bilim", 2, ["Earth is a planet.", "The planet looks blue from space."]),
        ("signal", "sinyal", "Teknoloji", 3, ["The phone lost its signal.", "A red signal means stop."]),
        ("memory", "hafıza", "Eğitim", 2, ["Memory improves with practice.", "The game trains your memory."]),
        ("window", "pencere", "Ev", 1, ["Open the window, please.", "The window is clean."]),
        ("garden", "bahçe", "Ev", 1, ["Flowers grow in the garden.", "They drink tea in the garden."]),
        ("puzzle", "bulmaca", "Oyun", 2, ["This puzzle is difficult.", "Wordle is a word puzzle."]),
        ("energy", "enerji", "Bilim", 2, ["Solar energy is clean.", "Children have a lot of energy."]),
        ("travel", "seyahat", "Günlük Yaşam", 2, ["Travel can teach new things.", "They travel by train."]),
        ("camera", "kamera", "Teknoloji", 1, ["The camera takes clear photos.", "My phone has a small camera."]),
    ]
    with db() as con:
        for eng, tur, topic, diff, samples in sample_words:
            cur = con.execute(
                """
                INSERT INTO words(user_id, eng_word_name, tur_word_name, topic, difficulty, picture, audio_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, eng, tur, topic, diff, "", "", now_iso()),
            )
            word_id = int(cur.lastrowid)
            for sample in samples:
                con.execute("INSERT INTO word_samples(word_id, sample) VALUES (?, ?)", (word_id, sample))
            # Demo için ilk 5 kelime öğrenilmiş havuza taşınmış görünür.
            if eng in {"brain", "night", "tiger", "robin", "noble"}:
                con.execute(
                    """
                    INSERT INTO quiz_progress(user_id, word_id, correct_streak, next_due_date, learned, last_answered_at, created_at)
                    VALUES (?, ?, 6, NULL, 1, ?, ?)
                    """,
                    (user_id, word_id, now_iso(), now_iso()),
                )


def get_user_by_id(user_id: int) -> Optional[sqlite3.Row]:
    with db() as con:
        return con.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()


def ensure_settings(user_id: int) -> sqlite3.Row:
    with db() as con:
        row = con.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            con.execute("INSERT INTO user_settings(user_id, new_word_count) VALUES (?, 10)", (user_id,))
            row = con.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        return row


def effective_today(user_id: int) -> str:
    settings = ensure_settings(user_id)
    return settings["demo_today"] or today_iso()


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires = datetime.now() + timedelta(days=7)
    with db() as con:
        con.execute(
            "INSERT INTO sessions(token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token, user_id, expires.isoformat(sep=" "), now_iso()),
        )
    return token


def delete_session(token: str) -> None:
    if token:
        with db() as con:
            con.execute("DELETE FROM sessions WHERE token = ?", (token,))


def parse_cookie(header_value: str) -> Dict[str, str]:
    cookies: Dict[str, str] = {}
    for part in (header_value or "").split(";"):
        if "=" in part:
            key, value = part.strip().split("=", 1)
            cookies[key] = unquote(value)
    return cookies


def get_user_from_cookie(cookie_header: str) -> Tuple[Optional[sqlite3.Row], str]:
    cookies = parse_cookie(cookie_header)
    token = cookies.get("session_token", "")
    if not token:
        return None, ""
    with db() as con:
        row = con.execute(
            """
            SELECT s.token, s.expires_at, u.*
            FROM sessions s
            JOIN users u ON u.user_id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
    if row is None:
        return None, ""
    try:
        if datetime.fromisoformat(row["expires_at"]) < datetime.now():
            delete_session(token)
            return None, ""
    except ValueError:
        return None, ""
    return row, token


def form_row(label: str, field_html: str, hint: str = "") -> str:
    hint_html = f'<small class="hint">{html_escape(hint)}</small>' if hint else ""
    return f'<label class="form-row"><span>{html_escape(label)}</span>{field_html}{hint_html}</label>'


def layout(title: str, body: str, user: Optional[sqlite3.Row] = None, message: str = "") -> str:
    nav = ""
    if user:
        nav = f"""
        <nav class="top-nav">
            <a href="/">Panel</a>
            <a href="/words">Kelimeler</a>
            <a href="/quiz">Sınav</a>
            <a href="/report">Analiz</a>
            <a href="/wordle">Wordle</a>
            <a href="/word-chain">Word Chain</a>
            <a href="/settings">Ayarlar</a>
            <a href="/help">Yardım</a>
            <a href="/logout">Çıkış</a>
        </nav>
        """
    msg = f'<div class="message">{html_escape(message)}</div>' if message else ""
    return f"""<!doctype html>
<html lang="tr">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{html_escape(title)} - 6 Sefer Kelime Oyunu</title>
    <link rel="stylesheet" href="/static/css/style.css">
</head>
<body>
<header class="hero">
    <div>
        <h1>6 Sefer Kelime Ezberleme Oyunu</h1>
        <p>Aralıklı tekrar, kelime sınavı, analiz, Wordle ve Word Chain modülleri</p>
    </div>
    <div class="user-badge">{html_escape(user['username']) if user else 'Misafir'}</div>
</header>
{nav}
<main class="container">
{msg}
{body}
</main>
<footer class="footer">Mustafa Ünal - 212803013 | Python standart kütüphanesi + SQLite ile hazırlanmıştır.</footer>
</body>
</html>"""


def card(title: str, content: str, extra_class: str = "") -> str:
    return f'<section class="card {extra_class}"><h2>{html_escape(title)}</h2>{content}</section>'


def require_login(handler: "VocabularyHandler") -> Optional[sqlite3.Row]:
    if handler.user is None:
        handler.redirect("/login?msg=" + quote("Devam etmek için giriş yapmalısınız."))
        return None
    return handler.user


def count_query(sql: str, params: Tuple = ()) -> int:
    with db() as con:
        row = con.execute(sql, params).fetchone()
    return int(row[0] or 0)


def get_word_samples(word_id: int) -> List[str]:
    with db() as con:
        rows = con.execute("SELECT sample FROM word_samples WHERE word_id = ? ORDER BY sample_id", (word_id,)).fetchall()
    return [row["sample"] for row in rows]


def save_upload(file_item, user_id: int, prefix: str) -> str:
    if not file_item or not getattr(file_item, "filename", ""):
        return ""
    filename = slugify_filename(file_item.filename)
    suffix = Path(filename).suffix.lower()
    safe_name = f"u{user_id}_{prefix}_{int(time.time())}_{secrets.token_hex(4)}{suffix}"
    target = UPLOAD_DIR / safe_name
    with target.open("wb") as f:
        shutil.copyfileobj(file_item.file, f, length=1024 * 1024)
    return f"/static/uploads/{safe_name}"


def quiz_words_for_user(user_id: int) -> List[sqlite3.Row]:
    today = effective_today(user_id)
    settings = ensure_settings(user_id)
    new_word_count = int(settings["new_word_count"] or 10)
    with db() as con:
        due_rows = con.execute(
            """
            SELECT w.*, p.correct_streak, p.next_due_date, p.learned
            FROM quiz_progress p
            JOIN words w ON w.word_id = p.word_id
            WHERE p.user_id = ? AND w.user_id = ? AND p.learned = 0
              AND p.next_due_date IS NOT NULL AND p.next_due_date <= ?
            ORDER BY p.next_due_date ASC, w.word_id ASC
            """,
            (user_id, user_id, today),
        ).fetchall()
        due_ids = [row["word_id"] for row in due_rows]
        if due_ids:
            placeholders = ",".join("?" for _ in due_ids)
            new_sql = f"""
                SELECT w.*, 0 AS correct_streak, NULL AS next_due_date, 0 AS learned
                FROM words w
                LEFT JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = ?
                WHERE w.user_id = ? AND p.progress_id IS NULL AND w.word_id NOT IN ({placeholders})
                ORDER BY RANDOM()
                LIMIT ?
            """
            params = [user_id, user_id, *due_ids, new_word_count]
        else:
            new_sql = """
                SELECT w.*, 0 AS correct_streak, NULL AS next_due_date, 0 AS learned
                FROM words w
                LEFT JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = ?
                WHERE w.user_id = ? AND p.progress_id IS NULL
                ORDER BY RANDOM()
                LIMIT ?
            """
            params = [user_id, user_id, new_word_count]
        new_rows = con.execute(new_sql, params).fetchall()
    return list(due_rows) + list(new_rows)


def all_turkish_options(user_id: int, correct_answer: str, limit: int = 3) -> List[str]:
    with db() as con:
        rows = con.execute(
            "SELECT tur_word_name FROM words WHERE user_id = ? AND tur_word_name <> ? ORDER BY RANDOM() LIMIT ?",
            (user_id, correct_answer, limit),
        ).fetchall()
    options = [row["tur_word_name"] for row in rows]
    options.append(correct_answer)
    random.shuffle(options)
    return options


def update_progress_after_answer(user_id: int, word_id: int, selected_answer: str, is_correct: bool) -> Tuple[int, str, bool]:
    today = effective_today(user_id)
    with db() as con:
        progress = con.execute(
            "SELECT * FROM quiz_progress WHERE user_id = ? AND word_id = ?", (user_id, word_id)
        ).fetchone()
        current_streak = int(progress["correct_streak"]) if progress else 0
        if is_correct:
            next_streak = current_streak + 1
            if next_streak >= 6:
                learned = True
                next_due = None
                next_streak = 6
            else:
                learned = False
                interval = REVIEW_INTERVALS_DAYS[next_streak - 1]
                next_due = add_days(today, interval)
        else:
            next_streak = 0
            learned = False
            next_due = today

        if progress:
            con.execute(
                """
                UPDATE quiz_progress
                   SET correct_streak = ?, next_due_date = ?, learned = ?, last_answered_at = ?
                 WHERE user_id = ? AND word_id = ?
                """,
                (next_streak, next_due, 1 if learned else 0, now_iso(), user_id, word_id),
            )
        else:
            con.execute(
                """
                INSERT INTO quiz_progress(user_id, word_id, correct_streak, next_due_date, learned, last_answered_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, word_id, next_streak, next_due, 1 if learned else 0, now_iso(), now_iso()),
            )
        con.execute(
            """
            INSERT INTO quiz_attempts(user_id, word_id, answer, correct, attempted_at, streak_after)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, word_id, selected_answer, 1 if is_correct else 0, now_iso(), next_streak),
        )
    return next_streak, next_due or "Öğrenildi", learned


def learned_words(user_id: int, min_length: int = 1) -> List[sqlite3.Row]:
    with db() as con:
        return con.execute(
            """
            SELECT w.* FROM words w
            JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = w.user_id
            WHERE w.user_id = ? AND p.learned = 1 AND LENGTH(w.eng_word_name) >= ?
            ORDER BY w.eng_word_name
            """,
            (user_id, min_length),
        ).fetchall()


def choose_word_chain(words: List[sqlite3.Row], count: int = 5) -> List[sqlite3.Row]:
    if len(words) <= count:
        return words[:]
    pool = words[:]
    random.shuffle(pool)
    best_chain: List[sqlite3.Row] = []
    for start in pool:
        chain = [start]
        used = {start["word_id"]}
        while len(chain) < count:
            last_letter = chain[-1]["eng_word_name"].strip().lower()[-1]
            candidates = [w for w in pool if w["word_id"] not in used and w["eng_word_name"].strip().lower().startswith(last_letter)]
            if not candidates:
                break
            nxt = random.choice(candidates)
            chain.append(nxt)
            used.add(nxt["word_id"])
        if len(chain) > len(best_chain):
            best_chain = chain
        if len(best_chain) == count:
            break
    if len(best_chain) < count:
        used = {w["word_id"] for w in best_chain}
        for w in pool:
            if w["word_id"] not in used:
                best_chain.append(w)
                used.add(w["word_id"])
            if len(best_chain) == count:
                break
    return best_chain[:count]


def generate_chain_story(chain: List[sqlite3.Row]) -> Tuple[str, str]:
    words = [w["eng_word_name"].capitalize() for w in chain]
    meanings = [w["tur_word_name"] for w in chain]
    if len(words) < 2:
        return "Yeterli kelime yok.", "En az iki öğrenilmiş kelime gerekir."
    transitions = []
    for index, word in enumerate(words):
        if index == 0:
            transitions.append(f"{word} adlı meraklı kahraman")
        elif index == 1:
            transitions.append(f"{word} vaktinde yola çıktı")
        elif index == 2:
            transitions.append(f"karşısına çıkan {word} işaretini takip etti")
        elif index == 3:
            transitions.append(f"ona {word} yol gösterdi")
        else:
            transitions.append(f"ve sonunda {word} bir başarıya dönüştü")
    story = ", ".join(transitions) + "."
    story += " Zincirde her kelimenin son harfi bir sonraki kelimeyi hatırlatacak şekilde kullanıldı."
    summary = " → ".join([f"{words[i]} ({meanings[i]})" for i in range(len(words))])
    return story, summary


def create_story_svg(chain: List[sqlite3.Row], story: str, user_id: int) -> str:
    filename = f"story_u{user_id}_{int(time.time())}_{secrets.token_hex(4)}.svg"
    target = GENERATED_DIR / filename
    words = [w["eng_word_name"].capitalize() for w in chain]
    rows = "".join(
        f'<text x="70" y="{165 + idx * 42}" font-size="28" font-family="Arial" fill="#1f2937">{html_escape(word)}</text>'
        f'<circle cx="38" cy="{155 + idx * 42}" r="14" fill="#2563eb" />'
        for idx, word in enumerate(words)
    )
    story_preview = html_escape(story[:145] + ("..." if len(story) > 145 else ""))
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">
  <defs>
    <linearGradient id="g" x1="0" x2="1" y1="0" y2="1">
      <stop offset="0%" stop-color="#dbeafe"/>
      <stop offset="100%" stop-color="#f8fafc"/>
    </linearGradient>
  </defs>
  <rect width="960" height="540" rx="36" fill="url(#g)"/>
  <text x="48" y="78" font-size="38" font-weight="700" font-family="Arial" fill="#0f172a">Word Chain Hikâyesi</text>
  <text x="50" y="115" font-size="18" font-family="Arial" fill="#475569">Öğrenilmiş kelimelerden otomatik görsel</text>
  {rows}
  <rect x="470" y="145" width="420" height="245" rx="24" fill="#ffffff" opacity="0.85"/>
  <text x="500" y="190" font-size="22" font-weight="700" font-family="Arial" fill="#0f172a">Hikâye Özeti</text>
  <foreignObject x="500" y="210" width="360" height="150">
    <div xmlns="http://www.w3.org/1999/xhtml" style="font-family:Arial; font-size:18px; color:#334155; line-height:1.45;">{story_preview}</div>
  </foreignObject>
  <text x="48" y="500" font-size="15" font-family="Arial" fill="#64748b">static/generated klasörüne kaydedildi.</text>
</svg>"""
    target.write_text(svg, encoding="utf-8")
    return f"/static/generated/{filename}"


def wordle_feedback(guess: str, target: str) -> str:
    guess = guess.lower()
    target = target.lower()
    cells = []
    for i, ch in enumerate(guess):
        if i < len(target) and ch == target[i]:
            cls = "ok"
        elif ch in target:
            cls = "near"
        else:
            cls = "bad"
        cells.append(f'<span class="tile {cls}">{html_escape(ch.upper())}</span>')
    return '<div class="wordle-row">' + ''.join(cells) + '</div>'


class VocabularyHandler(BaseHTTPRequestHandler):
    server_version = "VocabularyGame/1.0"

    def setup(self) -> None:
        super().setup()
        self.user: Optional[sqlite3.Row] = None
        self.session_token = ""

    def do_GET(self) -> None:
        self.user, self.session_token = get_user_from_cookie(self.headers.get("Cookie", ""))
        parsed = urlparse(self.path)
        path = parsed.path
        query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
        msg = query.get("msg", "")
        try:
            if path.startswith("/static/"):
                return self.serve_static(path)
            routes = {
                "/": self.get_dashboard,
                "/login": self.get_login,
                "/register": self.get_register,
                "/forgot-password": self.get_forgot_password,
                "/logout": self.get_logout,
                "/words": self.get_words,
                "/words/add": self.get_add_word,
                "/quiz": self.get_quiz,
                "/settings": self.get_settings,
                "/report": self.get_report,
                "/wordle": self.get_wordle,
                "/word-chain": self.get_word_chain,
                "/help": self.get_help,
            }
            handler = routes.get(path)
            if handler:
                handler(msg, query)
            else:
                self.respond_html(404, layout("Bulunamadı", card("404", "<p>Sayfa bulunamadı.</p>"), self.user))
        except Exception as exc:
            self.respond_html(500, layout("Hata", card("Hata", f"<p>{html_escape(exc)}</p>"), self.user))

    def do_POST(self) -> None:
        self.user, self.session_token = get_user_from_cookie(self.headers.get("Cookie", ""))
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            fields, files = self.parse_post()
            routes = {
                "/login": self.post_login,
                "/register": self.post_register,
                "/forgot-password": self.post_forgot_password,
                "/words/add": self.post_add_word,
                "/quiz": self.post_quiz,
                "/settings": self.post_settings,
                "/wordle": self.post_wordle,
                "/word-chain": self.post_word_chain,
            }
            handler = routes.get(path)
            if handler:
                handler(fields, files)
            else:
                self.respond_html(404, layout("Bulunamadı", card("404", "<p>POST sayfası bulunamadı.</p>"), self.user))
        except Exception as exc:
            self.respond_html(500, layout("Hata", card("Hata", f"<p>{html_escape(exc)}</p>"), self.user))

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def respond_html(self, status: int, content: str, extra_headers: Optional[List[Tuple[str, str]]] = None) -> None:
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, url: str, headers: Optional[List[Tuple[str, str]]] = None) -> None:
        self.send_response(303)
        self.send_header("Location", url)
        if headers:
            for key, value in headers:
                self.send_header(key, value)
        self.end_headers()

    def parse_post(self) -> Tuple[Dict[str, str], Dict[str, object]]:
        content_length = int(self.headers.get("Content-Length", 0) or 0)
        if content_length > MAX_UPLOAD_SIZE + 100_000:
            raise ValueError("Yükleme boyutu çok büyük.")
        content_type = self.headers.get("Content-Type", "")
        raw_bytes = self.rfile.read(content_length)
        if content_type.startswith("multipart/form-data"):
            message_bytes = (
                f"Content-Type: {content_type}\nMIME-Version: 1.0\n\n".encode("utf-8")
                + raw_bytes
            )
            message = BytesParser(policy=email_policy).parsebytes(message_bytes)
            fields: Dict[str, str] = {}
            files: Dict[str, object] = {}
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if not name:
                    continue
                filename = part.get_filename()
                payload = part.get_payload(decode=True) or b""
                if filename:
                    files[name] = UploadedFile(filename, payload)
                else:
                    charset = part.get_content_charset() or "utf-8"
                    fields[name] = payload.decode(charset, errors="replace")
            return fields, files
        raw = raw_bytes.decode("utf-8")
        parsed = parse_qs(raw, keep_blank_values=True)
        return {key: values[-1] for key, values in parsed.items()}, {}

    def serve_static(self, request_path: str) -> None:
        relative = unquote(request_path.replace("/static/", "", 1))
        target = (STATIC_DIR / relative).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(404)
            return
        mime, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def get_login(self, msg: str, query: Dict[str, str]) -> None:
        if self.user:
            return self.redirect("/")
        body = card("Giriş Yap", f"""
            <form method="post" class="form">
                {form_row('Kullanıcı adı', '<input name="username" required autocomplete="username">')}
                {form_row('Şifre', '<input name="password" required type="password" autocomplete="current-password">')}
                <button type="submit">Giriş yap</button>
            </form>
            <p class="muted">Demo: <strong>demo</strong> / <strong>demo123</strong></p>
            <p><a href="/register">Kayıt ol</a> · <a href="/forgot-password">Şifremi unuttum</a></p>
        """)
        self.respond_html(200, layout("Giriş", body, None, msg))

    def post_login(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        username = fields.get("username", "").strip()
        password = fields.get("password", "")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and verify_password(password, user["password_hash"]):
            token = create_session(int(user["user_id"]))
            return self.redirect("/?msg=" + quote("Giriş başarılı."), [("Set-Cookie", f"session_token={quote(token)}; Path=/; HttpOnly; SameSite=Lax")])
        self.redirect("/login?msg=" + quote("Kullanıcı adı veya şifre hatalı."))

    def get_register(self, msg: str, query: Dict[str, str]) -> None:
        body = card("Kayıt Ol", f"""
            <form method="post" class="form">
                {form_row('Kullanıcı adı', '<input name="username" required maxlength="255" autocomplete="username">')}
                {form_row('E-posta', '<input name="email" type="email" maxlength="255">', 'Şifremi unuttum ekranında kullanılır.')}
                {form_row('Şifre', '<input name="password" required type="password" minlength="4" autocomplete="new-password">')}
                {form_row('Şifre tekrar', '<input name="password2" required type="password" minlength="4" autocomplete="new-password">')}
                <button type="submit">Hesap oluştur</button>
            </form>
            <p><a href="/login">Zaten hesabım var</a></p>
        """)
        self.respond_html(200, layout("Kayıt", body, None, msg))

    def post_register(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        username = fields.get("username", "").strip()
        email = fields.get("email", "").strip()
        password = fields.get("password", "")
        password2 = fields.get("password2", "")
        if len(username) < 3:
            return self.redirect("/register?msg=" + quote("Kullanıcı adı en az 3 karakter olmalı."))
        if password != password2:
            return self.redirect("/register?msg=" + quote("Şifreler eşleşmiyor."))
        try:
            user_id = create_user(username, password, email)
            seed_demo_words(user_id)
        except sqlite3.IntegrityError:
            return self.redirect("/register?msg=" + quote("Bu kullanıcı adı zaten kayıtlı."))
        token = create_session(user_id)
        self.redirect("/?msg=" + quote("Kayıt tamamlandı."), [("Set-Cookie", f"session_token={quote(token)}; Path=/; HttpOnly; SameSite=Lax")])

    def get_forgot_password(self, msg: str, query: Dict[str, str]) -> None:
        body = card("Şifremi Unuttum", f"""
            <p class="muted">Okul projesi demosu için e-posta gönderimi yerine kullanıcı adı ve e-posta eşleşirse yeni şifre belirlenir.</p>
            <form method="post" class="form">
                {form_row('Kullanıcı adı', '<input name="username" required>')}
                {form_row('E-posta', '<input name="email" type="email">')}
                {form_row('Yeni şifre', '<input name="password" required type="password" minlength="4">')}
                <button type="submit">Şifreyi yenile</button>
            </form>
            <p><a href="/login">Giriş ekranına dön</a></p>
        """)
        self.respond_html(200, layout("Şifremi Unuttum", body, None, msg))

    def post_forgot_password(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        username = fields.get("username", "").strip()
        email = fields.get("email", "").strip()
        password = fields.get("password", "")
        with db() as con:
            user = con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if not user or (user["email"] or "") != email:
                return self.redirect("/forgot-password?msg=" + quote("Bilgiler eşleşmedi."))
            con.execute("UPDATE users SET password_hash = ? WHERE user_id = ?", (password_hash(password), user["user_id"]))
        self.redirect("/login?msg=" + quote("Şifre yenilendi. Yeni şifrenizle giriş yapabilirsiniz."))

    def get_logout(self, msg: str, query: Dict[str, str]) -> None:
        delete_session(self.session_token)
        self.redirect("/login?msg=" + quote("Çıkış yapıldı."), [("Set-Cookie", "session_token=; Path=/; Max-Age=0")])

    def get_dashboard(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        settings = ensure_settings(user_id)
        total_words = count_query("SELECT COUNT(*) FROM words WHERE user_id = ?", (user_id,))
        learned = count_query("SELECT COUNT(*) FROM quiz_progress WHERE user_id = ? AND learned = 1", (user_id,))
        due = count_query("SELECT COUNT(*) FROM quiz_progress WHERE user_id = ? AND learned = 0 AND next_due_date <= ?", (user_id, effective_today(user_id)))
        attempts = count_query("SELECT COUNT(*) FROM quiz_attempts WHERE user_id = ?", (user_id,))
        body = """
        <div class="grid stats">
            <div class="stat"><strong>{}</strong><span>Toplam kelime</span></div>
            <div class="stat"><strong>{}</strong><span>Öğrenilen</span></div>
            <div class="stat"><strong>{}</strong><span>Bugün tekrar</span></div>
            <div class="stat"><strong>{}</strong><span>Sınav cevabı</span></div>
        </div>
        """.format(total_words, learned, due, attempts)
        algorithm = """
        <p>Bu uygulama bir kelimeyi <strong>6 farklı doğru cevap</strong> sonunda öğrenilmiş sayar. Doğru cevaplardan sonra tekrar tarihleri sırayla 1 gün, 1 hafta, 1 ay, 3 ay, 6 ay ve 1 yıl sonrasına ayarlanır. Yanlış cevapta seri sıfırlanır.</p>
        <div class="actions">
            <a class="button" href="/quiz">Sınava başla</a>
            <a class="button secondary" href="/words/add">Kelime ekle</a>
            <a class="button secondary" href="/report">Analiz raporu</a>
        </div>
        """
        demo = f"""
        <p class="muted">Sınav tarihi: <strong>{html_escape(effective_today(user_id))}</strong>. Video demosunda zamanı ilerletmek için <a href="/settings">Ayarlar</a> ekranındaki demo tarihini kullanabilirsiniz.</p>
        <p class="muted">Yeni kelime çıkma sayısı: <strong>{settings['new_word_count']}</strong></p>
        """
        self.respond_html(200, layout("Panel", body + card("6 Sefer Tekrar Algoritması", algorithm) + card("Demo Bilgisi", demo), user, msg))

    def get_words(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        search = query.get("q", "").strip()
        with db() as con:
            if search:
                rows = con.execute(
                    """
                    SELECT w.*, COALESCE(p.correct_streak, 0) AS streak, COALESCE(p.learned, 0) AS learned, p.next_due_date
                    FROM words w
                    LEFT JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = w.user_id
                    WHERE w.user_id = ? AND (w.eng_word_name LIKE ? OR w.tur_word_name LIKE ? OR w.topic LIKE ?)
                    ORDER BY w.created_at DESC
                    """,
                    (user_id, f"%{search}%", f"%{search}%", f"%{search}%"),
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT w.*, COALESCE(p.correct_streak, 0) AS streak, COALESCE(p.learned, 0) AS learned, p.next_due_date
                    FROM words w
                    LEFT JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = w.user_id
                    WHERE w.user_id = ?
                    ORDER BY w.created_at DESC
                    """,
                    (user_id,),
                ).fetchall()
        items = []
        for w in rows:
            img = f'<img src="{html_escape(w["picture"])}" alt="{html_escape(w["eng_word_name"])}" class="thumb">' if w["picture"] else ""
            samples = "".join(f"<li>{html_escape(sample)}</li>" for sample in get_word_samples(int(w["word_id"])))
            status = "Öğrenildi" if w["learned"] else f"Seri: {w['streak']}/6"
            items.append(f"""
            <article class="word-item">
                {img}
                <div>
                    <h3>{html_escape(w['eng_word_name'])} <span>→ {html_escape(w['tur_word_name'])}</span></h3>
                    <p>Konu: <strong>{html_escape(w['topic'])}</strong> · Zorluk: {html_escape(w['difficulty'])} · {html_escape(status)} · Sonraki tekrar: {html_escape(w['next_due_date'] or '-')}</p>
                    <ul>{samples}</ul>
                </div>
            </article>
            """)
        body = f"""
        <div class="actions"><a class="button" href="/words/add">Yeni kelime ekle</a></div>
        <form method="get" class="inline-form">
            <input name="q" placeholder="Kelime, Türkçe karşılık veya konu ara" value="{html_escape(search)}">
            <button type="submit">Ara</button>
        </form>
        {''.join(items) if items else '<p>Henüz kelime yok.</p>'}
        """
        self.respond_html(200, layout("Kelimeler", card("Kelime Havuzu", body), user, msg))

    def get_add_word(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        body = f"""
        <form method="post" enctype="multipart/form-data" class="form">
            {form_row('İngilizce kelime', '<input name="eng_word_name" required maxlength="100">')}
            {form_row('Türkçe karşılığı', '<input name="tur_word_name" required maxlength="100">')}
            {form_row('Konu', '<input name="topic" value="Genel" maxlength="100">', 'Analiz raporu bu konu alanına göre yüzde hesaplar.')}
            {form_row('Zorluk', '<select name="difficulty"><option>1</option><option>2</option><option>3</option><option>4</option><option>5</option></select>')}
            {form_row('Örnek cümleler', '<textarea name="samples" rows="5" placeholder="Her satıra bir örnek cümle yazın"></textarea>')}
            {form_row('Resim', '<input name="picture" type="file" accept="image/*">')}
            {form_row('Ses dosyası opsiyonel', '<input name="audio" type="file" accept="audio/*">')}
            <button type="submit">Kelimeyi kaydet</button>
        </form>
        """
        self.respond_html(200, layout("Kelime Ekle", card("Kelime Ekleme Modülü", body), user, msg))

    def post_add_word(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        eng = fields.get("eng_word_name", "").strip().lower()
        tur = fields.get("tur_word_name", "").strip().lower()
        topic = fields.get("topic", "Genel").strip() or "Genel"
        try:
            difficulty = max(1, min(5, int(fields.get("difficulty", "1"))))
        except ValueError:
            difficulty = 1
        if not eng or not tur:
            return self.redirect("/words/add?msg=" + quote("İngilizce kelime ve Türkçe karşılık zorunludur."))
        picture_path = save_upload(files.get("picture"), user_id, "pic") if files.get("picture") else ""
        audio_path = save_upload(files.get("audio"), user_id, "audio") if files.get("audio") else ""
        samples = [line.strip() for line in fields.get("samples", "").splitlines() if line.strip()]
        with db() as con:
            cur = con.execute(
                """
                INSERT INTO words(user_id, eng_word_name, tur_word_name, topic, difficulty, picture, audio_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, eng, tur, topic, difficulty, picture_path, audio_path, now_iso()),
            )
            word_id = int(cur.lastrowid)
            for sample in samples:
                con.execute("INSERT INTO word_samples(word_id, sample) VALUES (?, ?)", (word_id, sample))
        self.redirect("/words?msg=" + quote("Kelime eklendi."))

    def get_quiz(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        words = quiz_words_for_user(user_id)
        if not words:
            body = "<p>Sınav için yeni veya tekrar zamanı gelmiş kelime yok. Yeni kelime ekleyebilir veya ayarlardan demo tarihini ilerletebilirsiniz.</p>"
            return self.respond_html(200, layout("Sınav", card("Sınav Modülü", body), user, msg))
        questions = []
        for index, w in enumerate(words, start=1):
            options = all_turkish_options(user_id, w["tur_word_name"])
            option_html = "".join(
                f'<label class="option"><input type="radio" name="q_{w["word_id"]}" value="{html_escape(opt)}" required> {html_escape(opt)}</label>'
                for opt in options
            )
            img = f'<img src="{html_escape(w["picture"])}" class="quiz-img" alt="kelime resmi">' if w["picture"] else ""
            samples = get_word_samples(int(w["word_id"]))
            sample_text = random.choice(samples) if samples else "Örnek cümle eklenmemiş."
            due_info = "Tekrar sorusu" if w["next_due_date"] else "Yeni kelime"
            questions.append(f"""
            <div class="question">
                <h3>{index}. {html_escape(w['eng_word_name'])}</h3>
                <p class="muted">{html_escape(due_info)} · Mevcut seri: {html_escape(w['correct_streak'])}/6</p>
                {img}
                <blockquote>{html_escape(sample_text)}</blockquote>
                {option_html}
            </div>
            """)
        body = f"""
        <p>Bugünün sınav tarihi: <strong>{html_escape(effective_today(user_id))}</strong></p>
        <form method="post" class="quiz-form">
            {''.join(questions)}
            <button type="submit">Cevapları gönder</button>
        </form>
        """
        self.respond_html(200, layout("Sınav", card("Sınav Modülü", body), user, msg))

    def post_quiz(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        results = []
        with db() as con:
            for key, selected in fields.items():
                if not key.startswith("q_"):
                    continue
                try:
                    word_id = int(key.split("_", 1)[1])
                except ValueError:
                    continue
                word = con.execute("SELECT * FROM words WHERE word_id = ? AND user_id = ?", (word_id, user_id)).fetchone()
                if not word:
                    continue
                is_correct = selected.strip().lower() == word["tur_word_name"].strip().lower()
                streak, next_due, learned = update_progress_after_answer(user_id, word_id, selected, is_correct)
                results.append((word, selected, is_correct, streak, next_due, learned))
        rows = []
        for word, selected, correct, streak, next_due, learned in results:
            cls = "correct" if correct else "wrong"
            rows.append(f"""
            <tr class="{cls}">
                <td>{html_escape(word['eng_word_name'])}</td>
                <td>{html_escape(word['tur_word_name'])}</td>
                <td>{html_escape(selected)}</td>
                <td>{'Doğru' if correct else 'Yanlış'}</td>
                <td>{html_escape(streak)}/6</td>
                <td>{html_escape(next_due)}</td>
            </tr>
            """)
        body = f"""
        <table>
            <thead><tr><th>Kelime</th><th>Doğru cevap</th><th>Seçiminiz</th><th>Sonuç</th><th>Seri</th><th>Sonraki tarih</th></tr></thead>
            <tbody>{''.join(rows)}</tbody>
        </table>
        <div class="actions"><a class="button" href="/quiz">Yeni sınav getir</a><a class="button secondary" href="/report">Analiz raporu</a></div>
        """
        self.respond_html(200, layout("Sınav Sonucu", card("Sınav Sonucu", body), user))

    def get_settings(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        settings = ensure_settings(int(user["user_id"]))
        demo_today = settings["demo_today"] or ""
        body = f"""
        <form method="post" class="form">
            {form_row('Yeni kelime çıkma sayısı', f'<input name="new_word_count" type="number" min="1" max="50" value="{html_escape(settings["new_word_count"])}">', 'Varsayılan değer 10. Belgede istenen değiştirilebilir sayı budur.')}
            {form_row('Demo sınav tarihi', f'<input name="demo_today" type="date" value="{html_escape(demo_today)}">', 'Boş bırakırsanız gerçek tarih kullanılır. Video demosunda 1 gün/1 hafta/1 ay tekrarlarını göstermek için kullanışlıdır.')}
            <button type="submit">Ayarları kaydet</button>
        </form>
        """
        self.respond_html(200, layout("Ayarlar", card("Ayarlar Modülü", body), user, msg))

    def post_settings(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        try:
            new_word_count = max(1, min(50, int(fields.get("new_word_count", "10"))))
        except ValueError:
            new_word_count = 10
        demo_today = fields.get("demo_today", "").strip() or None
        if demo_today:
            date.fromisoformat(demo_today)
        with db() as con:
            con.execute("UPDATE user_settings SET new_word_count = ?, demo_today = ? WHERE user_id = ?", (new_word_count, demo_today, user_id))
        self.redirect("/settings?msg=" + quote("Ayarlar kaydedildi."))

    def get_report(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        with db() as con:
            total_attempts = con.execute("SELECT COUNT(*) AS c FROM quiz_attempts WHERE user_id = ?", (user_id,)).fetchone()["c"]
            correct_attempts = con.execute("SELECT COUNT(*) AS c FROM quiz_attempts WHERE user_id = ? AND correct = 1", (user_id,)).fetchone()["c"]
            topic_rows = con.execute(
                """
                SELECT w.topic,
                       COUNT(a.attempt_id) AS total,
                       SUM(CASE WHEN a.correct = 1 THEN 1 ELSE 0 END) AS correct
                  FROM quiz_attempts a
                  JOIN words w ON w.word_id = a.word_id
                 WHERE a.user_id = ?
                 GROUP BY w.topic
                 ORDER BY w.topic
                """,
                (user_id,),
            ).fetchall()
            progress_rows = con.execute(
                """
                SELECT w.eng_word_name, w.tur_word_name, w.topic, p.correct_streak, p.next_due_date, p.learned
                  FROM quiz_progress p
                  JOIN words w ON w.word_id = p.word_id
                 WHERE p.user_id = ?
                 ORDER BY p.learned DESC, p.correct_streak DESC, w.eng_word_name
                """,
                (user_id,),
            ).fetchall()
        overall = round((correct_attempts / total_attempts) * 100, 1) if total_attempts else 0
        topic_html = []
        for row in topic_rows:
            total = int(row["total"] or 0)
            correct = int(row["correct"] or 0)
            percent = round((correct / total) * 100, 1) if total else 0
            topic_html.append(f"""
            <tr><td>{html_escape(row['topic'])}</td><td>{correct}/{total}</td><td>{percent}%</td><td><div class="bar"><span style="width:{percent}%"></span></div></td></tr>
            """)
        progress_html = "".join(
            f"<tr><td>{html_escape(r['eng_word_name'])}</td><td>{html_escape(r['tur_word_name'])}</td><td>{html_escape(r['topic'])}</td><td>{html_escape(r['correct_streak'])}/6</td><td>{'Evet' if r['learned'] else 'Hayır'}</td><td>{html_escape(r['next_due_date'] or '-')}</td></tr>"
            for r in progress_rows
        )
        body = f"""
        <div class="print-actions"><button onclick="window.print()">Raporu yazdır</button></div>
        <div class="grid stats">
            <div class="stat"><strong>{correct_attempts}/{total_attempts}</strong><span>Doğru cevap</span></div>
            <div class="stat"><strong>{overall}%</strong><span>Genel başarı</span></div>
        </div>
        <h3>Konu Bazlı Başarı</h3>
        <table><thead><tr><th>Konu</th><th>Doğru/Toplam</th><th>Yüzde</th><th>Grafik</th></tr></thead><tbody>{''.join(topic_html) if topic_html else '<tr><td colspan="4">Henüz sınav çözülmedi.</td></tr>'}</tbody></table>
        <h3>Kelime İlerleme Durumu</h3>
        <table><thead><tr><th>İngilizce</th><th>Türkçe</th><th>Konu</th><th>Seri</th><th>Öğrenildi</th><th>Sonraki</th></tr></thead><tbody>{progress_html or '<tr><td colspan="6">Kayıt yok.</td></tr>'}</tbody></table>
        """
        self.respond_html(200, layout("Analiz Raporu", card("Analiz Rapor Modülü", body), user, msg))

    def get_wordle(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        words = learned_words(user_id, 3)
        if not words:
            body = "<p>Wordle bulmacası için en az bir öğrenilmiş kelime gerekir. 6 sefer algoritmasını tamamlayan kelimeler burada görünür.</p>"
            return self.respond_html(200, layout("Wordle", card("Bulmaca / Wordle", body), user, msg))
        target = random.choice(words)
        word_len = len(target["eng_word_name"])
        body = f"""
        <p>Öğrenilmiş kelimelerden seçilen {word_len} harfli İngilizce kelimeyi 6 denemede bulun.</p>
        <form method="post" class="form compact">
            <input type="hidden" name="target_id" value="{html_escape(target['word_id'])}">
            <input type="hidden" name="guesses" value="">
            {form_row('Tahmin', f'<input name="guess" required maxlength="{word_len}" minlength="{word_len}" autocomplete="off">')}
            <button type="submit">Tahmin et</button>
        </form>
        <p class="muted">Yeşil: doğru harf/doğru yer, sarı: harf var ama yeri farklı, gri: harf yok.</p>
        """
        self.respond_html(200, layout("Wordle", card("Bulmaca / Wordle", body), user, msg))

    def post_wordle(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        try:
            target_id = int(fields.get("target_id", "0"))
        except ValueError:
            target_id = 0
        with db() as con:
            target = con.execute(
                """
                SELECT w.* FROM words w
                JOIN quiz_progress p ON p.word_id = w.word_id AND p.user_id = w.user_id
                WHERE w.user_id = ? AND w.word_id = ? AND p.learned = 1
                """,
                (user_id, target_id),
            ).fetchone()
        if not target:
            return self.redirect("/wordle?msg=" + quote("Hedef kelime bulunamadı."))
        guesses = [g for g in fields.get("guesses", "").split("|") if g]
        guess = fields.get("guess", "").strip().lower()
        if len(guess) != len(target["eng_word_name"]):
            return self.redirect("/wordle?msg=" + quote("Tahmin uzunluğu hedef kelimeyle aynı olmalı."))
        guesses.append(guess)
        rows = "".join(wordle_feedback(g, target["eng_word_name"]) for g in guesses)
        success = guess == target["eng_word_name"].lower()
        finished = success or len(guesses) >= 6
        if success:
            status = f"Tebrikler! Kelime: {html_escape(target['eng_word_name'])} → {html_escape(target['tur_word_name'])}"
        elif finished:
            status = f"Deneme hakkı bitti. Kelime: {html_escape(target['eng_word_name'])} → {html_escape(target['tur_word_name'])}"
        else:
            status = f"{6 - len(guesses)} hakkınız kaldı."
        next_form = ""
        if not finished:
            next_form = f"""
            <form method="post" class="form compact">
                <input type="hidden" name="target_id" value="{html_escape(target['word_id'])}">
                <input type="hidden" name="guesses" value="{html_escape('|'.join(guesses))}">
                {form_row('Yeni tahmin', f'<input name="guess" required maxlength="{len(target["eng_word_name"])}" minlength="{len(target["eng_word_name"])}" autocomplete="off">')}
                <button type="submit">Tahmin et</button>
            </form>
            """
        body = f"<p>{status}</p>{rows}{next_form}<div class='actions'><a class='button secondary' href='/wordle'>Yeni Wordle</a></div>"
        self.respond_html(200, layout("Wordle", card("Bulmaca / Wordle", body), user))

    def get_word_chain(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        body = """
        <p>Word Chain modülü öğrenilen kelimelerden 5 kelimelik zincir seçer, kısa hikâye ve görsel oluşturup uygulama içinde kaydeder.</p>
        <form method="post"><button type="submit">Word Chain oluştur</button></form>
        <p class="muted">Not: En iyi sonuç için en az 5 öğrenilmiş kelime gerekir. Demo kullanıcısında hazır örnek vardır.</p>
        """
        self.respond_html(200, layout("Word Chain", card("Story-7 Word Chain", body), user, msg))

    def post_word_chain(self, fields: Dict[str, str], files: Dict[str, object]) -> None:
        user = require_login(self)
        if not user:
            return
        user_id = int(user["user_id"])
        words = learned_words(user_id, 1)
        if len(words) < 5:
            return self.redirect("/word-chain?msg=" + quote("Word Chain için en az 5 öğrenilmiş kelime gerekiyor."))
        chain = choose_word_chain(words, 5)
        story, summary = generate_chain_story(chain)
        image_path = create_story_svg(chain, story, user_id)
        with db() as con:
            con.execute(
                """
                INSERT INTO word_chain_stories(user_id, words_json, story, summary, image_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, json.dumps([w["eng_word_name"] for w in chain], ensure_ascii=False), story, summary, image_path, now_iso()),
            )
        list_items = "".join(f"<li>{html_escape(w['eng_word_name'])} → {html_escape(w['tur_word_name'])}</li>" for w in chain)
        body = f"""
        <h3>Seçilen Zincir</h3>
        <ol>{list_items}</ol>
        <h3>Hikâye</h3>
        <p>{html_escape(story)}</p>
        <h3>Özet</h3>
        <p>{html_escape(summary)}</p>
        <img src="{html_escape(image_path)}" class="story-img" alt="Word Chain görseli">
        <div class="actions"><a class="button secondary" href="/word-chain">Yeni hikâye oluştur</a></div>
        """
        self.respond_html(200, layout("Word Chain", card("Story-7 Word Chain Sonucu", body), user))

    def get_help(self, msg: str, query: Dict[str, str]) -> None:
        user = require_login(self)
        if not user:
            return
        body = """
        <h3>Video gösterim sırası</h3>
        <ol>
            <li>Kayıt ol veya demo kullanıcıyla giriş yap.</li>
            <li>Kelime ekleme ekranında İngilizce/Türkçe kelime, örnek cümle ve resim ekle.</li>
            <li>Ayarlar ekranında yeni kelime sayısını değiştir.</li>
            <li>Sınav ekranında doğru/yanlış cevapları göster; yanlış cevapta serinin sıfırlandığını anlat.</li>
            <li>Demo tarihini ilerleterek 1 gün, 1 hafta, 1 ay aralıklarını göster.</li>
            <li>Analiz raporunu açıp yazdır düğmesine bas.</li>
            <li>Wordle ve Word Chain ekranlarını demo kullanıcısıyla göster.</li>
        </ol>
        <h3>6 tekrar tarihleri</h3>
        <p>Doğru cevap sonrası tekrarlar: 1 gün, 1 hafta, 1 ay, 3 ay, 6 ay, 1 yıl. Yanlış cevapta correct_streak değeri 0 olur ve süreç baştan başlar.</p>
        """
        self.respond_html(200, layout("Yardım", card("Yardım / README Özeti", body), user, msg))


def main() -> None:
    init_db()
    port = int(os.environ.get("PORT", DEFAULT_PORT))
    server = ThreadingHTTPServer(("127.0.0.1", port), VocabularyHandler)
    print(f"Uygulama hazır: http://127.0.0.1:{port}")
    print("Demo kullanıcı: demo / demo123")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatıldı.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
