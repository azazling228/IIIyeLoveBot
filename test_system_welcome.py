import tempfile
import unittest
from pathlib import Path

import database


class SystemWelcomeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "welcome.db")
        database.init_database()

    def tearDown(self):
        database.DATABASE_NAME = self.original_database_name
        self.temp_dir.cleanup()

    def create_profile(self, user_id):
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

    def test_database_initialization_updates_welcome_for_existing_users(self):
        for user_id in (101, 202):
            self.create_profile(user_id)

        connection = database.get_connection()
        try:
            connection.execute(
                "UPDATE system_messages SET text = 'Old welcome' "
                "WHERE notification_key = 'welcome'"
            )
            connection.commit()
        finally:
            connection.close()

        database.init_database()

        connection = database.get_connection()
        try:
            messages = connection.execute(
                """
                SELECT recipient_id, text
                FROM system_messages
                WHERE notification_key = 'welcome'
                """
            ).fetchall()
        finally:
            connection.close()

        self.assertEqual(len(messages), 2)
        self.assertEqual(
            {message["recipient_id"] for message in messages},
            {101, 202},
        )
        self.assertEqual(
            {message["text"] for message in messages},
            {database.SYSTEM_CHAT_WELCOME},
        )


if __name__ == "__main__":
    unittest.main()
