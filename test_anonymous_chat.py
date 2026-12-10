import tempfile
import unittest
from pathlib import Path

import database


class AnonymousChatDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_name = database.DATABASE_NAME
        database.DATABASE_NAME = str(Path(self.temp_dir.name) / "anonymous.db")
        database.init_database()

    def tearDown(self):
        database.DATABASE_NAME = self.original_database_name
        self.temp_dir.cleanup()

    def create_profile(self, user_id, gender, age, city):
        database.create_user(
            telegram_id=user_id,
            name=f"User {user_id}",
            age=age,
            gender=gender,
            city=city,
            search_gender="all",
            search_age_min=18,
            search_age_max=100,
            photo_file_id=None,
            photo_file_ids=[],
        )

    def test_search_matches_mutual_preferences_and_keeps_profiles_private(self):
        self.create_profile(101, "female", 25, "Moscow")
        self.create_profile(202, "male", 30, "moscow")

        waiting = database.start_anonymous_search(
            101, "male", target_age=30, target_city="MOSCOW"
        )
        self.assertEqual(waiting["status"], "searching")
        matched = database.start_anonymous_search(
            202, "female", target_age=25, target_city=" Moscow "
        )
        self.assertEqual(matched["status"], "matched")
        self.assertEqual(matched["partner_id"], 101)

        state = database.get_anonymous_search_state(101)
        self.assertEqual(state["status"], "matched")
        self.assertNotIn("partner_id", state)
        room = database.get_anonymous_chat(matched["chat_id"], 101)
        self.assertFalse(room["partner_profile_revealed"])
        self.assertFalse(database.has_anonymous_profile_reveal(101, 202))
        self.assertEqual(database.reveal_anonymous_profile(matched["chat_id"], 101), 202)
        self.assertTrue(database.has_anonymous_profile_reveal(202, 101))
        self.assertFalse(database.has_anonymous_profile_reveal(101, 202))
        partner_room = database.get_anonymous_chat(matched["chat_id"], 202)
        self.assertTrue(partner_room["partner_profile_revealed"])

        message = database.add_anonymous_message(
            matched["chat_id"], 101, "Привет!"
        )
        self.assertEqual(message["partner_id"], 202)
        history = database.get_anonymous_messages(matched["chat_id"])
        self.assertEqual(history[0]["text"], "Привет!")
        self.assertEqual(database.get_anonymous_unread_count(202), 1)
        database.mark_anonymous_messages_read(matched["chat_id"], 202)
        self.assertEqual(database.get_anonymous_unread_count(202), 0)

        self.assertEqual(
            database.close_anonymous_chat(matched["chat_id"], 101),
            202,
        )
        self.assertFalse(database.has_anonymous_profile_reveal(202, 101))
        self.assertEqual(database.get_anonymous_search_state(202)["status"], "idle")

    def test_search_requires_mutual_preferences_and_can_be_cancelled(self):
        self.create_profile(303, "female", 25, "Moscow")
        self.create_profile(404, "male", 30, "Moscow")

        database.start_anonymous_search(
            303, "male", target_age=30, target_city="Moscow"
        )
        result = database.start_anonymous_search(
            404, "female", target_age=25, target_city="Saint Petersburg"
        )
        self.assertEqual(result["status"], "searching")
        self.assertEqual(database.get_anonymous_search_state(303)["status"], "searching")
        self.assertTrue(database.cancel_anonymous_search(303))
        self.assertEqual(database.get_anonymous_search_state(303)["status"], "idle")


if __name__ == "__main__":
    unittest.main()
