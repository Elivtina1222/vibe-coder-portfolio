#!/usr/bin/env python3
"""
Вайб/код — мини-сервер для сайта и приёма заявок.

Что делает:
1. Отдаёт статический сайт из папки проекта.
2. Принимает POST /api/lead из формы.
3. Одновременно отправляет заявку в Telegram и MAX.
4. Всегда пишет заявку в data/leads.ndjson.
   Если один из каналов упал — дублирует её в data/fallback-leads.ndjson.
5. Возвращает ответ, по которому сайт показывает подтверждение.

Запуск:
    python server.py

Настройки берутся из .env рядом с этим файлом или из переменных окружения.
Смотрите .env.example.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ---------------------------------------------------------------------------
# Настройки
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
MOSCOW = timezone(timedelta(hours=3))


def load_env(path: Path) -> None:
    """Простой парсер .env без сторонних библиотек."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env(ROOT / ".env")

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

MAX_TOKEN = os.getenv("MAX_TOKEN", "").strip()
MAX_CHAT_ID = os.getenv("MAX_CHAT_ID", "").strip()
MAX_USER_ID = os.getenv("MAX_USER_ID", "").strip()
MAX_API_BASE = os.getenv("MAX_API_BASE", "https://platform-api2.max.ru").rstrip("/")

DATA_DIR = Path(os.getenv("LEAD_DATA_DIR", str(ROOT / "data"))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
LEADS_FILE = DATA_DIR / "leads.ndjson"
FALLBACK_FILE = DATA_DIR / "fallback-leads.ndjson"

RATE_LIMIT = int(os.getenv("RATE_LIMIT", "6"))
RATE_WINDOW = int(os.getenv("RATE_WINDOW", "600"))  # секунды
MAX_BODY = 64 * 1024

DEMO_MODE = os.getenv("LEAD_DEMO_MODE", "0") == "1"

PUBLIC_FILES = {"/", "/index.html", "/privacy.html", "/robots.txt", "/sitemap.xml", "/favicon.ico"}
PUBLIC_PREFIXES = ("/css/", "/js/", "/assets/")

MAX_NAME = 80
MAX_CONTACT = 120
MAX_TASK = 2000
MAX_DEADLINE = 80
MAX_SERVICE = 80
MAX_SOURCE = 80
MAX_PAGE = 500

rate_lock = threading.Lock()
rate_buckets: dict[str, list[float]] = {}


def now_moscow() -> datetime:
    return datetime.now(MOSCOW)


def clean(value: object, limit: int, keep_newlines: bool = False) -> str:
    """Убираем управляющие символы, обрезаем длину."""
    if value is None:
        return ""
    text = str(value).replace("\x00", "").strip()
    if keep_newlines:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = re.sub(r"\n{4,}", "\n\n\n", text)
    else:
        text = re.sub(r"\s+", " ", text)
    return text[:limit].strip()


def channel_state(name: str, ok: bool, error: str = "") -> dict:
    return {"channel": name, "ok": ok, "error": error[:500]}


def post_json(url: str, payload: dict, headers: dict, timeout: int = 9) -> tuple[bool, str]:
    """POST JSON через стандартную библиотеку. Возвращает (успех, текст ошибки)."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as response:
            raw = response.read(8000).decode("utf-8", errors="replace")
            if 200 <= response.status < 300:
                return True, ""
            return False, f"HTTP {response.status}: {raw[:300]}"
    except urllib.error.HTTPError as error:
        try:
            detail = error.read(1000).decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        return False, f"HTTP {error.code}: {detail[:300]}"
    except Exception as error:  # таймауты, DNS, TLS и прочее
        return False, f"{type(error).__name__}: {error}"[:500]


def send_telegram(text: str) -> dict:
    if DEMO_MODE:
        return channel_state("telegram", True, "demo mode")
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return channel_state("telegram", False, "не заданы TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID")

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    ok, error = post_json(
        url,
        {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "disable_web_page_preview": True,
        },
        {"Content-Type": "application/json"},
    )
    return channel_state("telegram", ok, error)


def send_max(text: str) -> dict:
    if DEMO_MODE:
        return channel_state("max", True, "demo mode")
    if not MAX_TOKEN:
        return channel_state("max", False, "не задан MAX_TOKEN")

    target: dict[str, str] = {}
    if MAX_CHAT_ID:
        target["chat_id"] = MAX_CHAT_ID
    elif MAX_USER_ID:
        target["user_id"] = MAX_USER_ID
    else:
        return channel_state("max", False, "не заданы MAX_CHAT_ID или MAX_USER_ID")

    url = f"{MAX_API_BASE}/messages?{urllib.parse.urlencode(target)}"
    ok, error = post_json(
        url,
        {"text": text},
        {
            "Authorization": MAX_TOKEN,
            "Content-Type": "application/json",
        },
    )
    return channel_state("max", ok, error)


def build_message(lead: dict, lead_id: str) -> str:
    lines = [
        "🔥 Новая заявка с сайта",
        "",
        f"Имя: {lead['name']}",
        f"Контакт: {lead['contact']}",
        f"Задача: {lead['task']}",
        f"Срок: {lead['deadline']}",
        f"Услуга: {lead.get('service') or 'не выбрана'}",
        f"Форма: {lead.get('source') or 'Сайт'}",
        f"Страница: {lead.get('page') or '—'}",
        "",
        f"ID: {lead_id}",
        f"Время: {now_moscow().strftime('%d.%m.%Y %H:%M')} МСК",
    ]
    return "\n".join(lines)[:4000]


def append_ndjson(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")


def allow_request(ip: str) -> bool:
    """Простейший лимит: не больше RATE_LIMIT заявок с одного IP за окно."""
    if RATE_LIMIT <= 0:
        return True
    now = time.time()
    with rate_lock:
        bucket = [stamp for stamp in rate_buckets.get(ip, []) if now - stamp < RATE_WINDOW]
        if len(bucket) >= RATE_LIMIT:
            rate_buckets[ip] = bucket
            return False
        bucket.append(now)
        rate_buckets[ip] = bucket

        # периодически чистим старые адреса
        if len(rate_buckets) > 500:
            for address in list(rate_buckets):
                fresh = [stamp for stamp in rate_buckets[address] if now - stamp < RATE_WINDOW]
                if fresh:
                    rate_buckets[address] = fresh
                else:
                    del rate_buckets[address]
        return True


# ---------------------------------------------------------------------------
# HTTP-сервер
# ---------------------------------------------------------------------------


class Handler(SimpleHTTPRequestHandler):
    server_version = "VibeCode/1.0"
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    # --- утилиты ответа -----------------------------------------------------

    def send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def end_headers(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'; "
            "object-src 'none'; "
            "img-src 'self' data:; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; "
            "script-src 'self'; "
            "connect-src 'self'",
        )
        if path.startswith(PUBLIC_PREFIXES):
            self.send_header("Cache-Control", "public, max-age=3600")
        elif path.endswith((".html", "/")):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    # --- GET ---------------------------------------------------------------

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/api/health":
            self.send_json(200, {
                "ok": True,
                "telegram_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
                "max_configured": bool(MAX_TOKEN and (MAX_CHAT_ID or MAX_USER_ID)),
                "demo_mode": DEMO_MODE,
            })
            return

        if path.startswith("/api/"):
            self.send_json(404, {"ok": False, "message": "Метод не найден."})
            return

        if not self.is_public(path):
            self.send_error(404, "Not found")
            return

        if path == "/":
            self.path = "/index.html"

        super().do_GET()

    def is_public(self, path: str) -> bool:
        if path in PUBLIC_FILES:
            return True
        if any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES):
            return ".." not in path and not path.endswith((".py", ".env", ".ndjson"))
        return False

    # --- POST --------------------------------------------------------------

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/lead":
            self.send_json(404, {"ok": False, "message": "Метод не найден."})
            return

        if not self.check_content_type():
            self.send_json(415, {"ok": False, "message": "Нужен Content-Type: application/json."})
            return

        content_length = self.headers.get("Content-Length")
        try:
            length = int(content_length or "0")
        except ValueError:
            length = 0

        if length <= 0:
            self.send_json(400, {"ok": False, "message": "Пустой запрос."})
            return

        if length > MAX_BODY:
            self.send_json(413, {"ok": False, "message": "Слишком большой запрос."})
            return

        raw = self.rfile.read(length)

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"ok": False, "message": "Не удалось прочитать данные формы."})
            return

        if not isinstance(payload, dict):
            self.send_json(400, {"ok": False, "message": "Неверный формат данных."})
            return

        # Ловушка для ботов: человек это поле не видит.
        if clean(payload.get("company"), 200):
            self.send_json(200, {"ok": True, "delivered": True, "spam": True})
            return

        client_ip = self.get_client_ip()
        if not allow_request(client_ip):
            self.send_json(429, {
                "ok": False,
                "message": "Слишком много заявок за короткое время. Попробуйте позже или напишите в Telegram.",
            })
            return

        lead = {
            "name": clean(payload.get("name"), MAX_NAME),
            "contact": clean(payload.get("contact"), MAX_CONTACT),
            "task": clean(payload.get("task"), MAX_TASK, keep_newlines=True),
            "deadline": clean(payload.get("deadline"), MAX_DEADLINE),
            "service": clean(payload.get("service"), MAX_SERVICE),
            "source": clean(payload.get("source"), MAX_SOURCE),
            "page": clean(payload.get("page"), MAX_PAGE),
            "consent": payload.get("consent") is True,
        }

        if len(lead["name"]) < 1:
            self.send_json(400, {"ok": False, "message": "Не указано имя."})
            return
        if len(lead["contact"]) < 3:
            self.send_json(400, {"ok": False, "message": "Не указан контакт для ответа."})
            return
        if len(lead["task"]) < 5:
            self.send_json(400, {"ok": False, "message": "Слишком короткое описание задачи."})
            return
        if not lead["deadline"]:
            self.send_json(400, {"ok": False, "message": "Не указан желаемый срок."})
            return
        if not lead["consent"]:
            self.send_json(400, {"ok": False, "message": "Нужно согласие на обработку данных."})
            return

        lead_id = uuid.uuid4().hex[:10]
        created = now_moscow()
        message = build_message(lead, lead_id)

        with ThreadPoolExecutor(max_workers=2) as pool:
            telegram_result = pool.submit(send_telegram, message)
            max_result = pool.submit(send_max, message)
            channels = {
                "telegram": telegram_result.result(),
                "max": max_result.result(),
            }

        delivered = channels["telegram"]["ok"] or channels["max"]["ok"]
        both_delivered = channels["telegram"]["ok"] and channels["max"]["ok"]

        record = {
            "id": lead_id,
            "created_at": created.isoformat(),
            "name": lead["name"],
            "contact": lead["contact"],
            "task": lead["task"],
            "deadline": lead["deadline"],
            "service": lead["service"],
            "source": lead["source"],
            "page": lead["page"],
            "consent": lead["consent"],
            "delivery": channels,
            "delivered": delivered,
            "both_delivered": both_delivered,
        }

        try:
            append_ndjson(LEADS_FILE, record)
            if not both_delivered:
                append_ndjson(FALLBACK_FILE, record)
        except OSError as error:
            self.log_error("Не удалось записать заявку в журнал: %s", error)
            self.send_json(500, {
                "ok": False,
                "message": "Не удалось сохранить заявку. Напишите, пожалуйста, в Telegram.",
            })
            return

        self.log_message(
            "Заявка %s от %s: telegram=%s max=%s",
            lead_id,
            lead["name"],
            channels["telegram"]["ok"],
            channels["max"]["ok"],
        )

        self.send_json(200, {
            "ok": True,
            "id": lead_id,
            "delivered": delivered,
            "both_delivered": both_delivered,
            "channels": {
                "telegram": channels["telegram"]["ok"],
                "max": channels["max"]["ok"],
            },
        })

    def check_content_type(self) -> bool:
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        return content_type == "application/json"

    def get_client_ip(self) -> str:
        """IP посетителя с учётом reverse proxy (Nginx/Caddy/Cloudflare)."""
        forwarded = (self.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded[:64]
        real = (self.headers.get("X-Real-IP") or "").strip()
        if real:
            return real[:64]
        cloudflare = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cloudflare:
            return cloudflare[:64]
        return (self.client_address[0] if self.client_address else "unknown")[:64]

    def log_message(self, fmt: str, *args) -> None:
        stamp = time.strftime("%H:%M:%S")
        sys.stdout.write(f"[{stamp}] {self.client_address[0]} {fmt % args}\n")
        sys.stdout.flush()


class VibeServer(ThreadingHTTPServer):
    """Сервер, который не засоряет консоль обрывами соединений браузера."""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    server = VibeServer((HOST, PORT), Handler)

    print("──────────────────────────────────────────────")
    print("  Вайб/код — сервер запущен")
    print(f"  Сайт:   http://localhost:{PORT}/")
    print(f"  Заявки: http://localhost:{PORT}/api/health")
    print(f"  Журнал: {LEADS_FILE}")
    print("  Telegram:", "настроен" if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID else "НЕ настроен")
    print("  MAX:     ", "настроен" if MAX_TOKEN and (MAX_CHAT_ID or MAX_USER_ID) else "НЕ настроен")
    if DEMO_MODE:
        print("  ВНИМАНИЕ: LEAD_DEMO_MODE=1 — доставка имитируется.")
    print("  Остановка: Ctrl+C")
    print("──────────────────────────────────────────────")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстанавливаю сервер…")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
