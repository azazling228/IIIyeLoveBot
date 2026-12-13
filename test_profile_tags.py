import unittest

from profile_tags import (
    PROFILE_TAG_CATEGORIES,
    PROFILE_TAGS_BY_ID,
    normalize_profile_tags,
    profile_tag_details,
)


class ProfileTagsTests(unittest.TestCase):
    def test_shue_is_third_and_furry_follows_with_all_tags(self):
        category = PROFILE_TAG_CATEGORIES[2]
        self.assertEqual(category["id"], "shue")
        self.assertEqual(category["name"], "🧬 ШУЕ")
        self.assertEqual(len(category["tags"]), 23)
        furry_category = PROFILE_TAG_CATEGORIES[3]
        self.assertEqual(furry_category["id"], "furry")
        self.assertEqual(furry_category["name"], "✨ Фурри")
        self.assertEqual(
            furry_category["tags"],
            (
                "Фурри", "фурри-Новичок", "Старожил фурри-фандома",
                "Есть фурсона", "Есть фурсьют", "Ищу фурри-друзей",
                "Ищу фурри-пару",
                "Хочу познакомиться с фурри", "Рисую фурри",
                "Заказываю фурри-арты", "Делаю фурсьюты", "Люблю Furmeet",
                "Посещаю конвенты", "Играю в фурри-VRChat",
                "Участвую в фурри-RP",
                "Коллекционирую фурри-мерч", "Toony", "Kemono", "Realistic",
                "Feral", "Anthro", "Scalies", "Avians", "Dragons",
                "Cute furry", "Dark furry",
            ),
        )
        self.assertEqual(len(PROFILE_TAG_CATEGORIES), 16)

    def test_normalizes_duplicates_and_preserves_selection_order(self):
        selected = ["music:0", "shue:0", "music:0"]
        self.assertEqual(normalize_profile_tags(selected), ["music:0", "shue:0"])

    def test_rejects_more_than_seven_tags(self):
        with self.assertRaises(ValueError):
            normalize_profile_tags(list(PROFILE_TAGS_BY_ID)[:8])

    def test_rejects_unknown_tag_ids(self):
        with self.assertRaises(ValueError):
            normalize_profile_tags(["unknown:0"])

    def test_resolves_selected_tag_labels(self):
        details = profile_tag_details(["shue:0"])
        self.assertEqual(details[0]["label"], "Школа сук")
        self.assertEqual(details[0]["category_id"], "shue")


if __name__ == "__main__":
    unittest.main()
