import hashlib
import hmac
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer

import database
from miniapp import create_miniapp_app


class RecordingBot:
    def __init__(self):
        self.sent_messages = []

    async def send_message(self, chat_id, text):
        self.sent_messages.append((chat_id, text))


class SupportRequestTests(unittest.IsolatedAsyncioTestCase):
    bot_token = "test-bot-token"
    admin_id = 999

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "support.db")
        database.init_database()
        self.bot = RecordingBot()
        self.app = create_miniapp_app(
            self.bot,
            self.bot_token,
            admin_id=self.admin_id,
        )
        for user_id in (101, 202):
            database.create_user(
                telegram_id=user_id,
                name=f"User {user_id}",
                age=25,
                gender="female",
                city="Moscow",
                search_gender="all",
                search_age_min=18,
                search_age_max=100,
                photo_file_id=None,
                photo_file_ids=[],
            )

    async def asyncSetUp(self):
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        database.DATABASE_NAME = self.original_database_name
        self.temp_dir.cleanup()

    def auth_header(self, user_id):
        values = {
            "auth_date": str(int(time.time())),
            "user": json.dumps({"id": user_id}, separators=(",", ":")),
        }
        data_check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(values.items())
        )
        secret_key = hmac.new(
            b"WebAppData",
            self.bot_token.encode(),
            hashlib.sha256,
        ).digest()
        values["hash"] = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256,
        ).hexdigest()
        return {"Authorization": f"tma {urlencode(values)}"}

    async def test_request_lifecycle_and_admin_history(self):
        response = await self.client.post(
            "/api/support/requests",
            headers=self.auth_header(101),
            json={},
        )
        self.assertEqual(response.status, 201)
        request_id = (await response.json())["request_id"]

        duplicate = await self.client.post(
            "/api/support/requests",
            headers=self.auth_header(101),
            json={},
        )
        self.assertEqual((await duplicate.json())["request_id"], request_id)

        response = await self.client.post(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(101),
            json={"text": "Нужна помощь"},
        )
        self.assertEqual(response.status, 201)
        self.assertEqual(self.bot.sent_messages[0][0], self.admin_id)
        self.assertIn(f"Обращении {request_id}", self.bot.sent_messages[0][1])

        response = await self.client.get(
            "/api/admin/support",
            headers=self.auth_header(self.admin_id),
        )
        self.assertEqual(response.status, 200)
        self.assertEqual((await response.json())["requests"][0]["id"], request_id)

        response = await self.client.get(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(202),
        )
        self.assertEqual(response.status, 404)

        response = await self.client.post(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(202),
            json={"text": "Чужое сообщение"},
        )
        self.assertEqual(response.status, 404)

        response = await self.client.post(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(self.admin_id),
            json={"text": "Здравствуйте!"},
        )
        self.assertEqual(response.status, 201)
        self.assertIn(
            (101, "💬 Администратор ответил на Обращение "
             f"{request_id}:\n\nЗдравствуйте!"),
            self.bot.sent_messages,
        )

        response = await self.client.get(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(101),
        )
        self.assertEqual(response.status, 200)
        messages = (await response.json())["messages"]
        self.assertEqual([message["text"] for message in messages], [
            "Нужна помощь",
            "Здравствуйте!",
        ])

        response = await self.client.post(
            f"/api/admin/support/{request_id}/close",
            headers=self.auth_header(self.admin_id),
            json={},
        )
        self.assertEqual(response.status, 200)

        response = await self.client.get(
            f"/api/support/requests/{request_id}/messages",
            headers=self.auth_header(101),
        )
        self.assertEqual(response.status, 404)

        response = await self.client.get(
            "/api/chats",
            headers=self.auth_header(101),
        )
        self.assertIsNone((await response.json())["support_request"])

        history = database.get_admin_action_history()
        self.assertEqual(history[0]["action_type"], "close_support_request")
        self.assertEqual(history[0]["target_id"], 101)
        self.assertEqual(history[0]["item_id"], request_id)

        response = await self.client.get(
            "/api/admin/support",
            headers=self.auth_header(self.admin_id),
        )
        requests = (await response.json())["requests"]
        self.assertEqual(requests[0]["status"], "closed")
        next_request = await self.client.post(
            "/api/support/requests",
            headers=self.auth_header(101),
            json={},
        )
        self.assertNotEqual(
            (await next_request.json())["request_id"],
            request_id,
        )

    async def test_non_admin_cannot_list_or_close_requests(self):
        request_id = database.create_support_request(101)
        response = await self.client.get(
            "/api/admin/support",
            headers=self.auth_header(101),
        )
        self.assertEqual(response.status, 403)

        response = await self.client.post(
            f"/api/admin/support/{request_id}/close",
            headers=self.auth_header(101),
            json={},
        )
        self.assertEqual(response.status, 403)
        self.assertEqual(
            database.get_open_support_request(101)["id"],
            request_id,
        )

    async def test_profile_report_sends_admin_notification(self):
        response = await self.client.post(
            "/api/profiles/202/report",
            headers=self.auth_header(101),
            json={"reason_type": "spam", "reason_details": ""},
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(self.bot.sent_messages[0][0], self.admin_id)
        self.assertIn("Жалоба на анкету", self.bot.sent_messages[0][1])
        self.assertTrue(database.is_report_notified(101, 202))

    async def test_expired_ban_is_removed_and_reported_once(self):
        expires_at = (
            datetime.now(timezone.utc) - timedelta(hours=1)
        ).strftime("%Y-%m-%d %H:%M:%S")
        connection = database.get_connection()
        try:
            connection.execute(
                """
                INSERT INTO user_bans (
                    telegram_id, banned_by, reason, expires_at
                ) VALUES (?, ?, ?, ?)
                """,
                (101, self.admin_id, "Test", expires_at),
            )
            connection.commit()
        finally:
            connection.close()

        expired = database.expire_timed_user_bans()
        self.assertEqual(len(expired), 1)
        self.assertEqual(expired[0]["telegram_id"], 101)
        self.assertIsNone(database.get_user_ban(101))
        self.assertEqual(database.expire_timed_user_bans(), [])

    async def test_reengagement_candidates_use_7_14_30_day_stages(self):
        connection = database.get_connection()
        try:
            connection.execute(
                "UPDATE users SET last_active_at = datetime('now', '-8 days') "
                "WHERE telegram_id = 101"
            )
            connection.execute(
                "UPDATE users SET last_active_at = datetime('now', '-15 days') "
                "WHERE telegram_id = 202"
            )
            connection.commit()
        finally:
            connection.close()

        candidates = database.get_reengagement_candidates()
        stages = {
            candidate["telegram_id"]: candidate["stage"]
            for candidate in candidates
        }
        self.assertEqual(stages[101], "7")
        self.assertEqual(stages[202], "14")

    def test_existing_admin_history_migrates_and_keeps_entries(self):
        connection = database.get_connection()
        try:
            connection.execute("DROP TABLE admin_action_history")
            connection.execute("""
                CREATE TABLE admin_action_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_type TEXT NOT NULL CHECK (
                        action_type IN (
                            'ban', 'unban', 'dismiss_report',
                            'delete_post', 'delete_comment'
                        )
                    ),
                    actor_id INTEGER NOT NULL,
                    actor_name TEXT NOT NULL,
                    target_id INTEGER NOT NULL,
                    target_name TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    duration_seconds INTEGER,
                    expires_at TEXT,
                    report_id INTEGER,
                    reporter_id INTEGER,
                    reporter_name TEXT,
                    report_reason TEXT NOT NULL DEFAULT '',
                    item_id INTEGER,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            connection.execute(
                """
                INSERT INTO admin_action_history (
                    action_type, actor_id, actor_name, target_id, target_name
                ) VALUES ('ban', 999, 'Admin', 101, 'User 101')
                """
            )
            connection.commit()
        finally:
            connection.close()

        database.init_database()
        history = database.get_admin_action_history()
        self.assertEqual(history[0]["action_type"], "ban")

        self.assertTrue(database.close_support_request(
            database.create_support_request(101),
            self.admin_id,
        ))
        self.assertEqual(
            database.get_admin_action_history()[0]["action_type"],
            "close_support_request",
        )


if __name__ == "__main__":
    unittest.main()
