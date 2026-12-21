import hashlib
import hmac
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer

import database
from furry_badges import FURRY_BADGES, furry_badge_details
from miniapp import create_miniapp_app


class FurryBadgeTests(unittest.IsolatedAsyncioTestCase):
    bot_token = "test-bot-token"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "furry.db")
        database.init_database()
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
        self.bot = object()
        self.app = create_miniapp_app(self.bot, self.bot_token)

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

    def test_badge_catalog_and_persistence_validation(self):
        self.assertEqual(len(FURRY_BADGES), 11)
        self.assertEqual(
            furry_badge_details("wolf")["phrase"],
            "Аууу! Кто тут?",
        )
        self.assertIsNone(furry_badge_details("unknown"))

        self.assertTrue(database.update_furry_badge(101, "fox"))
        self.assertEqual(database.get_user(101)["furry_badge"], "fox")
        with self.assertRaises(ValueError):
            database.update_furry_badge(101, "unknown")

    def test_badges_are_available_in_matches_and_quiz_ranking(self):
        database.update_furry_badge(202, "rabbit")
        database.create_match(101, 202)
        match = database.get_matches(101, include_last_message=True)[0]
        self.assertEqual(match["furry_badge"], "rabbit")

        connection = database.get_connection()
        try:
            connection.execute(
                """
                INSERT INTO quiz_results (user_id, score, total_questions)
                VALUES (?, ?, ?)
                """,
                (202, 8, 10),
            )
            connection.commit()
        finally:
            connection.close()
        entry = database.get_quiz_leaderboard()[0]
        self.assertEqual(entry["furry_badge"], "rabbit")

    async def test_profile_badge_and_public_sticker_asset(self):
        database.update_furry_badge(101, "fox")

        response = await self.client.get(
            "/api/me",
            headers=self.auth_header(101),
        )
        self.assertEqual(response.status, 200)
        profile = await response.json()
        self.assertEqual(profile["furry_badge"]["id"], "fox")
        self.assertEqual(profile["furry_badge"]["phrase"], "Хи-хи, приветик!")

        response = await self.client.get(profile["furry_badge"]["image"])
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "image/png")
        self.assertGreater(len(await response.read()), 0)

    async def test_anonymous_feed_post_does_not_expose_badge(self):
        database.update_furry_badge(101, "fox")
        database.create_feed_post(101, "all", "Публичный пост")
        database.create_feed_post(101, "all", "Анонимный пост", is_anonymous=True)
        comment_post_id = database.create_feed_post(202, "all", "Пост для комментариев")
        database.create_feed_comment(101, comment_post_id, "Открытый комментарий")
        database.create_feed_comment(
            101,
            comment_post_id,
            "Анонимный комментарий",
            is_anonymous=True,
        )

        response = await self.client.get(
            "/api/feed?board=all",
            headers=self.auth_header(202),
        )
        self.assertEqual(response.status, 200)
        posts = (await response.json())["posts"]
        public_post = next(
            post for post in posts if post["content"] == "Публичный пост"
        )
        anonymous_post = next(
            post for post in posts if post["content"] == "Анонимный пост"
        )
        self.assertEqual(public_post["furry_badge"]["id"], "fox")
        self.assertIsNone(anonymous_post["furry_badge"])

        response = await self.client.get(
            f"/api/feed/posts/{comment_post_id}/comments",
            headers=self.auth_header(202),
        )
        self.assertEqual(response.status, 200)
        comments = (await response.json())["comments"]
        public_comment = next(
            comment
            for comment in comments
            if comment["content"] == "Открытый комментарий"
        )
        anonymous_comment = next(
            comment
            for comment in comments
            if comment["content"] == "Анонимный комментарий"
        )
        self.assertEqual(public_comment["furry_badge"]["id"], "fox")
        self.assertIsNone(anonymous_comment["furry_badge"])
