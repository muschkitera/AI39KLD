#!/usr/bin/env python3
"""Telegram bot with long polling and a built-in Mini App server."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
WEBAPP_DIR = ROOT / "webapp"
API_ROOT = "https://api.telegram.org"

_state_lock = threading.Lock()
_bot_polling = False
_bot_username = ""


class ConfigError(SystemExit):
    """Raised when required configuration is missing."""


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_token() -> str:
    token = env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ConfigError(
            "Не задана переменная окружения TELEGRAM_BOT_TOKEN.\n"
            "Создайте бота в @BotFather, скопируйте токен и выполните:\n"
            "  export TELEGRAM_BOT_TOKEN='ваш_токен'\n"
            "Либо скопируйте .env.example в .env и укажите токен там.\n"
            "Токен нельзя хранить в коде и нельзя коммитить в репозиторий."
        )
    return token


def load_webapp_url() -> str:
    url = env("WEBAPP_URL")
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ConfigError(
            "WEBAPP_URL должен быть публичным HTTPS-адресом, например "
            "https://example.com/\n"
            "Telegram открывает Mini App только по HTTPS."
        )
    return url


def load_port() -> int:
    raw = env("PORT", "8080")
    try:
        port = int(raw)
    except ValueError as exc:
        raise ConfigError("PORT должен быть целым числом.") from exc
    if not 1 <= port <= 65535:
        raise ConfigError("PORT должен быть в диапазоне 1–65535.")
    return port


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def set_polling(active: bool, username: str = "") -> None:
    global _bot_polling, _bot_username
    with _state_lock:
        _bot_polling = active
        if username:
            _bot_username = username


def status_payload() -> dict[str, Any]:
    with _state_lock:
        return {
            "ok": True,
            "service": "telegram-mini-app",
            "bot_polling": _bot_polling,
            "bot_username": _bot_username,
            "mini_app": True,
        }


class MiniAppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(WEBAPP_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("webapp: " + (format % args) + "\n")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/status":
            body = json.dumps(status_payload(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path in ("/", "/index.html"):
            self.path = "/index.html"
        super().do_GET()


def start_web_server(port: int) -> ThreadingHTTPServer:
    if not WEBAPP_DIR.is_dir():
        raise ConfigError(f"Не найдена папка Mini App: {WEBAPP_DIR}")
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), MiniAppHandler)
    except OSError as exc:
        raise ConfigError(
            f"Не удалось запустить сервер Mini App на порту {port}: {exc}. "
            "Освободите порт или задайте другой PORT."
        ) from None
    thread = threading.Thread(target=server.serve_forever, name="webapp", daemon=True)
    thread.start()
    return server


class TelegramAPI:
    def __init__(self, token: str) -> None:
        self._token = token

    def call(self, method: str, payload: dict[str, Any] | None = None, timeout: int = 60) -> Any:
        url = f"{API_ROOT}/bot{self._token}/{method}"
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram API {method} вернул HTTP {exc.code}: {self._safe(detail)}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Не удалось вызвать Telegram API {method}: {exc.reason}") from None
        parsed = json.loads(raw)
        if not parsed.get("ok"):
            description = parsed.get("description", "неизвестная ошибка")
            raise RuntimeError(f"Telegram API {method}: {self._safe(str(description))}")
        return parsed.get("result")

    def _safe(self, text: str) -> str:
        return text.replace(self._token, "***")


def reply_keyboard(webapp_url: str) -> dict[str, Any] | None:
    if not webapp_url:
        return None
    return {
        "keyboard": [[{"text": "Открыть приложение", "web_app": {"url": webapp_url}}]],
        "resize_keyboard": True,
    }


def send_message(api: TelegramAPI, chat_id: int, text: str, webapp_url: str) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    markup = reply_keyboard(webapp_url)
    if markup:
        payload["reply_markup"] = markup
    api.call("sendMessage", payload)


def configure_bot(api: TelegramAPI, webapp_url: str) -> str:
    me = api.call("getMe")
    username = str(me.get("username") or "")
    api.call(
        "setMyCommands",
        {
            "commands": [
                {"command": "start", "description": "Начать общение с ботом"},
                {"command": "help", "description": "Как пользоваться ботом"},
                {"command": "status", "description": "Статус бота и приложения"},
            ]
        },
    )
    if webapp_url:
        api.call(
            "setChatMenuButton",
            {
                "menu_button": {
                    "type": "web_app",
                    "text": "Приложение",
                    "web_app": {"url": webapp_url},
                }
            },
        )
    else:
        api.call("setChatMenuButton", {"menu_button": {"type": "commands"}})
    return username


def start_text(first_name: str, webapp_url: str) -> str:
    name = first_name or "друг"
    lines = [
        f"Привет, {name}!",
        "Я бот с приложением внутри Telegram.",
        "Напишите любое сообщение — я отвечу в этом чате.",
    ]
    if webapp_url:
        lines.append("Приложение можно открыть кнопкой «Открыть приложение» или кнопкой меню.")
    else:
        lines.append(
            "Mini App ещё не подключён: задайте публичный HTTPS-адрес в WEBAPP_URL "
            "и укажите его в BotFather."
        )
    return "\n".join(lines)


def help_text(webapp_url: str) -> str:
    lines = [
        "Команды:",
        "/start — приветствие и кнопка приложения",
        "/help — эта справка",
        "/status — короткий статус бота",
        "",
        "Любой текст я повторю в чате с короткой пометкой.",
    ]
    if webapp_url:
        lines.append("Кнопка меню «Приложение» открывает Mini App со статусом бота.")
    return "\n".join(lines)


def status_text(username: str, webapp_url: str) -> str:
    bot_name = f"@{username}" if username else "бот"
    app_line = webapp_url if webapp_url else "не задан (нужен публичный HTTPS URL)"
    return (
        f"{bot_name} работает.\n"
        f"Режим: long polling.\n"
        f"Mini App: {app_line}"
    )


def handle_update(api: TelegramAPI, update: dict[str, Any], webapp_url: str, username: str) -> None:
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return

    web_app_data = message.get("web_app_data")
    if isinstance(web_app_data, dict):
        raw = str(web_app_data.get("data") or "")
        send_message(
            api,
            int(chat_id),
            "Приложение прислало статус:\n" + (raw or "пустые данные"),
            webapp_url,
        )
        return

    text = str(message.get("text") or "").strip()
    if not text:
        send_message(api, int(chat_id), "Я умею отвечать на текстовые сообщения.", webapp_url)
        return

    first_name = str((message.get("from") or {}).get("first_name") or "")
    command = text.split()[0].split("@", 1)[0].lower()
    if command == "/start":
        send_message(api, int(chat_id), start_text(first_name, webapp_url), webapp_url)
    elif command == "/help":
        send_message(api, int(chat_id), help_text(webapp_url), webapp_url)
    elif command == "/status":
        send_message(api, int(chat_id), status_text(username, webapp_url), webapp_url)
    else:
        send_message(api, int(chat_id), f"Вы написали: {text}", webapp_url)


def poll_forever(api: TelegramAPI, webapp_url: str, username: str) -> None:
    offset = 0
    set_polling(True, username)
    print("Бот запущен в режиме long polling. Остановка: Ctrl+C", flush=True)
    while True:
        try:
            updates = api.call(
                "getUpdates",
                {"offset": offset, "timeout": 30, "allowed_updates": ["message", "edited_message"]},
                timeout=40,
            )
        except RuntimeError as exc:
            print(f"Ошибка long polling: {exc}", file=sys.stderr, flush=True)
            time.sleep(3)
            continue
        if not isinstance(updates, list):
            continue
        for update in updates:
            if not isinstance(update, dict):
                continue
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                offset = update_id + 1
            try:
                handle_update(api, update, webapp_url, username)
            except RuntimeError as exc:
                print(f"Не удалось обработать обновление: {exc}", file=sys.stderr, flush=True)


def main() -> int:
    load_dotenv(ROOT / ".env")
    token = load_token()
    webapp_url = load_webapp_url()
    port = load_port()

    start_web_server(port)
    print(f"Mini App доступен локально: http://127.0.0.1:{port}/", flush=True)
    if webapp_url:
        print(f"Публичный адрес Mini App: {webapp_url}", flush=True)
    else:
        print(
            "WEBAPP_URL не задан. Бот будет отвечать в чате, "
            "но кнопку Mini App Telegram примет только после публичного HTTPS URL.",
            flush=True,
        )

    api = TelegramAPI(token)
    try:
        username = configure_bot(api, webapp_url)
    except RuntimeError as exc:
        print(f"Не удалось подключиться к Telegram: {exc}", file=sys.stderr)
        return 1

    if username:
        print(f"Подключён бот @{username}", flush=True)
    try:
        poll_forever(api, webapp_url, username)
    except KeyboardInterrupt:
        print("\nБот остановлен.", flush=True)
        set_polling(False)
        return 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
