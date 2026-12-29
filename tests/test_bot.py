#!/usr/bin/env python3
"""Checks that do not need a real Telegram token."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bot  # noqa: E402


class MissingTokenTest(unittest.TestCase):
    def test_missing_token_exits_with_clear_message(self) -> None:
        env = os.environ.copy()
        env.pop("TELEGRAM_BOT_TOKEN", None)
        env.pop("WEBAPP_URL", None)
        result = subprocess.run(
            [sys.executable, str(ROOT / "bot.py")],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        combined = result.stdout + result.stderr
        self.assertIn("TELEGRAM_BOT_TOKEN", combined)
        self.assertNotRegex(combined, r"\d{8,}:[A-Za-z0-9_-]{20,}")

    def test_http_webapp_url_is_rejected(self) -> None:
        env = os.environ.copy()
        env["TELEGRAM_BOT_TOKEN"] = "placeholder-token-not-real"
        env["WEBAPP_URL"] = "http://example.com/app"
        result = subprocess.run(
            [sys.executable, str(ROOT / "bot.py")],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("HTTPS", result.stderr)
        self.assertNotIn("placeholder-token-not-real", result.stdout + result.stderr)


class MiniAppServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        bot.set_polling(True, "demo_bot")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), bot.MiniAppHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        bot.set_polling(False)

    def test_index_is_russian_status_screen(self) -> None:
        with urllib.request.urlopen(self.base + "/", timeout=5) as response:
            html = response.read().decode("utf-8")
        self.assertIn("Статус бота", html)
        self.assertIn("Проверяем подключение", html)
        self.assertIn("telegram-web-app.js", html)
        self.assertIn('href="styles.css"', html)
        self.assertIn('src="app.js"', html)

    def test_status_api(self) -> None:
        with urllib.request.urlopen(self.base + "/api/status", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["bot_polling"])
        self.assertEqual(payload["bot_username"], "demo_bot")


if __name__ == "__main__":
    unittest.main()
