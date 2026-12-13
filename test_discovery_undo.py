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
from miniapp import create_miniapp_app


class DiscoveryUndoTests(unittest.IsolatedAsyncioTestCase):
    bot_token = "test-bot-token"

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "discovery.db")
        database.init_database()
        self.app = create_miniapp_app(None, self.bot_token)
        for user_id in (101, 202, 303):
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
        return f"tma {urlencode(values)}"

    async def test_undo_endpoint_returns_latest_skipped_profile_and_keeps_view(self):
        database.add_view(101, 202)
        database.add_skip(101, 202)
        database.add_view(101, 303)
        database.add_skip(101, 303)

        response = await self.client.post(
            "/api/discover/undo",
            headers={"Authorization": self.auth_header(101)},
        )
        self.assertEqual(response.status, 200)
        self.assertEqual((await response.json())["profile"]["id"], 303)
        self.assertTrue(database.has_viewed(101, 303))

        response = await self.client.post(
            "/api/discover/undo",
            headers={"Authorization": self.auth_header(101)},
        )
        self.assertEqual((await response.json())["profile"]["id"], 202)

        response = await self.client.post(
            "/api/discover/undo",
            headers={"Authorization": self.auth_header(101)},
        )
        self.assertIsNone((await response.json())["profile"])


if __name__ == "__main__":
    unittest.main()
