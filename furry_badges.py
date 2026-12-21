FURRY_BADGES = {
    "wolf": {
        "emoji": "🐺",
        "name": "Волк",
        "phrase": "Аууу! Кто тут?",
        "filename": "wolf.png",
    },
    "fox": {
        "emoji": "🦊",
        "name": "Лиса",
        "phrase": "Хи-хи, приветик!",
        "filename": "fox.png",
    },
    "cat": {
        "emoji": "🐱",
        "name": "Кот",
        "phrase": "Мяу. Ты кто?",
        "filename": "cat.png",
    },
    "dragon": {
        "emoji": "🐉",
        "name": "Дракон",
        "phrase": "Ррр! Обнимашки?",
        "filename": "dragon.png",
    },
    "dog": {
        "emoji": "🐶",
        "name": "Собака",
        "phrase": "УРААА! ТЫ ПРИШЁЛ!",
        "filename": "dog.png",
    },
    "raccoon": {
        "emoji": "🦝",
        "name": "Енот",
        "phrase": "О, вкусняшки принёс?",
        "filename": "raccoon.png",
    },
    "rabbit": {
        "emoji": "🐰",
        "name": "Кролик",
        "phrase": "Прыг-привет!",
        "filename": "rabbit.png",
    },
    "tiger": {
        "emoji": "🐯",
        "name": "Тигр",
        "phrase": "Ррр! Не бойся, я добрый",
        "filename": "tiger.png",
    },
    "lion": {
        "emoji": "🦁",
        "name": "Лев",
        "phrase": "Привет, подданный!",
        "filename": "lion.png",
    },
    "deer": {
        "emoji": "🦌",
        "name": "Олень",
        "phrase": "Ой, привет! 🌿",
        "filename": "deer.png",
    },
    "badger": {
        "emoji": "🦡",
        "name": "Медоед",
        "phrase": "Чё надо? :3",
        "filename": "badger.png",
    },
}

BADGE_ASSET_VERSION = 2


def furry_badge_details(badge_id):
    badge = FURRY_BADGES.get(badge_id)
    if not badge:
        return None
    return {
        "id": badge_id,
        **badge,
        "image": f"/badges/furry/{badge_id}?v={BADGE_ASSET_VERSION}",
    }
