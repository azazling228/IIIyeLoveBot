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


class AdminStatisticsTests(unittest.IsolatedAsyncioTestCase):
    bot_token = "test-bot-token"
    admin_id = 999

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "statistics.db")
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
        self.app = create_miniapp_app(
            object(),
            self.bot_token,
            admin_id=self.admin_id,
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

    async def test_admin_can_filter_statistics_and_non_admin_is_rejected(self):
        database.record_bot_user_seen(303)
        database.record_bot_user_seen(303)
        database.create_match(101, 202)
        database.create_match(101, 202)
        database.add_report(101, 202, "Reason")
        database.add_report(101, 202, "Duplicate")
        post_id = database.create_feed_post(101, "all", "A post")
        database.create_feed_comment(202, post_id, "A comment")
        database.delete_user(101)
        today = datetime.now(timezone.utc).date()
        query = urlencode({
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
        })

        response = await self.client.get(
            f"/api/admin/statistics?{query}",
            headers=self.auth_header(self.admin_id),
        )
        self.assertEqual(response.status, 200)
        statistics = await response.json()
        self.assertEqual(statistics["totals"]["new_users"], 1)
        self.assertEqual(statistics["totals"]["profiles_created"], 2)
        self.assertEqual(statistics["totals"]["profiles_deleted"], 1)
        self.assertEqual(statistics["totals"]["matches_created"], 1)
        self.assertEqual(statistics["totals"]["reports_received"], 1)
        self.assertEqual(statistics["current_profiles"], 1)
        self.assertEqual(statistics["series"][0]["date"], today.isoformat())
        self.assertEqual(statistics["bucket"], "day")

        response = await self.client.get(
            f"/api/admin/statistics?{query}",
            headers=self.auth_header(101),
        )
        self.assertEqual(response.status, 403)

    async def test_statistics_reject_invalid_or_reversed_periods(self):
        headers = self.auth_header(self.admin_id)
        response = await self.client.get(
            "/api/admin/statistics?start_date=2026-02-31&end_date=2026-03-01",
            headers=headers,
        )
        self.assertEqual(response.status, 400)

        start = datetime.now(timezone.utc).date()
        end = start - timedelta(days=1)
        response = await self.client.get(
            "/api/admin/statistics?"
            + urlencode({
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
            }),
            headers=headers,
        )
        self.assertEqual(response.status, 400)

    async def test_existing_profiles_are_not_counted_as_new_on_first_seen(self):
        database.init_database()
        self.assertFalse(database.record_bot_user_seen(101))

    def test_graph_buckets_change_for_longer_periods(self):
        today = datetime.now(timezone.utc).date()
        weekly_start = today - timedelta(days=100)
        weekly = database.get_bot_statistics(
            weekly_start.isoformat(),
            today.isoformat(),
        )
        self.assertEqual(weekly["bucket"], "week")
        self.assertGreater(len(weekly["series"]), 7)
        self.assertLess(len(weekly["series"]), 20)

        monthly_start = today - timedelta(days=800)
        monthly = database.get_bot_statistics(
            monthly_start.isoformat(),
            today.isoformat(),
        )
        self.assertEqual(monthly["bucket"], "month")
        self.assertGreater(len(monthly["series"]), 20)
        self.assertLess(len(monthly["series"]), 30)
