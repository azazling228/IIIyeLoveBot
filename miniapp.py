import asyncio
import hashlib
import hmac
import json
import logging
import math
import os
import random
import re
import secrets
import sqlite3
import tempfile
import time
from io import BytesIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl

import aiohttp
from aiohttp import web
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramNetworkError,
)
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup

from database import (
    add_like,
    add_block,
    add_report,
    dismiss_report,
    is_report_notified,
    mark_report_notified,
    add_message,
    add_skip,
    add_view,
    create_match,
    get_incoming_likes,
    get_match,
    get_message,
    get_matches,
    get_messages,
    ensure_system_welcome,
    get_system_messages,
    get_system_chat_summary,
    mark_system_messages_read,
    create_support_request,
    get_open_support_request,
    get_support_requests,
    get_support_request,
    get_support_messages,
    add_support_message,
    mark_support_messages_read,
    get_support_unread_count,
    close_support_request,
    get_next_profile,
    get_user,
    get_user_ban,
    get_active_user_bans,
    get_admin_action_history,
    get_bot_statistics,
    get_profile_photo_ids,
    get_feed_posts,
    get_reports,
    create_feed_post,
    has_public_feed_post,
    get_feed_post,
    get_feed_comments,
    create_feed_comment,
    delete_feed_post,
    delete_feed_comment,
    get_connection,
    create_user,
    start_anonymous_search,
    get_anonymous_search_state,
    get_anonymous_unread_count,
    get_anonymous_chat,
    has_anonymous_profile_reveal,
    get_anonymous_messages,
    add_anonymous_message,
    mark_anonymous_messages_read,
    reveal_anonymous_profile,
    cancel_anonymous_search,
    close_anonymous_chat,
    get_quiz_best_result,
    get_quiz_leaderboard,
    get_quiz_rating,
    quiz_account_status,
    start_quiz_session,
    finish_quiz_session,
    delete_quiz_results,
    update_quiz_title_visibility,
    has_like,
    has_viewed,
    is_blocked,
    message_matches_banned_words,
    mark_messages_read,
    delete_match,
    delete_user,
    create_user_ban,
    remove_user_ban,
    remove_like,
    reset_views,
    undo_last_skip,
    update_profile_active,
    update_profile_preferences,
    update_search_settings,
    update_profile_fields,
    update_message_media_file_id,
    touch_user_activity,
    record_bot_user_seen,
)
from quiz_data import QUESTIONS, quiz_title
from furry_badges import furry_badge_details
from profile_tags import (
    PROFILE_TAG_CATEGORIES,
    normalize_profile_tags,
    profile_tag_details,
)


MINIAPP_DIR = Path(__file__).resolve().parent / "miniapp"
PRIVATE_LOCATION_FILE = Path("/app/data/private_user_locations.json")
MAX_INIT_DATA_AGE = 60 * 60 * 24
MAX_CHAT_MESSAGE_LENGTH = 3900
MAX_CHAT_MEDIA_SIZE = 20 * 1024 * 1024
MAX_FEED_POST_LENGTH = 2000
MAX_FEED_COMMENT_LENGTH = 1000
MAX_REPORT_REASON_LENGTH = 500
MAX_ADMIN_BAN_REASON_LENGTH = 500
ADMIN_BAN_DURATIONS_SECONDS = {
    "hour": 60 * 60,
    "day": 24 * 60 * 60,
    "three-days": 3 * 24 * 60 * 60,
    "week": 7 * 24 * 60 * 60,
    "month": 30 * 24 * 60 * 60,
    "forever": None,
}
ADMIN_BAN_REPORT_DURATIONS = {
    "hour": "на 1 час",
    "day": "на 1 день",
    "three-days": "на 3 дня",
    "week": "на неделю",
    "month": "на месяц",
    "forever": "навсегда",
}
REPORT_REASON_LABELS = {
    "spam": "Спам или реклама",
    "harassment": "Оскорбления или травля",
    "inappropriate_content": "Неприемлемый контент",
    "fake_profile": "Фейковый профиль",
    "scam": "Мошенничество или обман",
    "other": "Другое",
}
FEED_BOARDS = {"boys", "girls", "all", "shue"}
MAX_QUIZ_QUESTIONS = len(QUESTIONS)
_LOCATION_FILE_LOCK = asyncio.Lock()
_GEOCODING_LOCK = asyncio.Lock()
_LAST_GEOCODING_REQUEST = 0.0


def _current_quiz_month():
    moscow_time = datetime.now(timezone(timedelta(hours=3)))
    return moscow_time.strftime("%Y-%m")


def validate_init_data(init_data, bot_token, now=None):
    if not init_data or not bot_token:
        raise ValueError("Missing Telegram authentication data")

    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate Telegram authentication fields")
        received_hash = data.pop("hash")
        auth_date = int(data["auth_date"])
        telegram_user = json.loads(data["user"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Malformed Telegram authentication data") from exc

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(data.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode(),
        hashlib.sha256,
    ).digest()
    expected_hash = hmac.new(
        secret_key,
        data_check_string.encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(received_hash, expected_hash):
        raise ValueError("Invalid Telegram authentication signature")

    current_time = int(time.time()) if now is None else now
    if auth_date > current_time + 30:
        raise ValueError("Telegram authentication date is in the future")
    if current_time - auth_date > MAX_INIT_DATA_AGE:
        raise ValueError("Telegram authentication data has expired")
    if not isinstance(telegram_user, dict) or type(telegram_user.get("id")) is not int:
        raise ValueError("Invalid Telegram user")

    return telegram_user


def _normalize_admin_ids(admin_ids):
    if admin_ids is None:
        return frozenset()
    if isinstance(admin_ids, int):
        return frozenset({admin_ids})
    return frozenset(admin_ids)


def _quiz_title_for_user(user_id, rating, admin_ids, show_title=None):
    if show_title is None:
        show_title = rating.get("show_title", True) if rating else True
    if not show_title:
        return None
    if user_id in _normalize_admin_ids(admin_ids):
        return "Лега"
    return quiz_title(rating["percent"])["name"] if rating else None


def _profile_payload(profile, admin_ids=None):
    rating = get_quiz_rating(profile["telegram_id"])
    photo_ids = get_profile_photo_ids(profile)
    profile_tags = json.loads(profile["profile_tags"] or "[]")
    return {
        "id": profile["telegram_id"],
        "name": profile["name"],
        "age": profile["age"],
        "gender": profile["gender"],
        "city": profile["city"],
        "description": profile["description"] or "",
        "profile_tags": profile_tag_details(profile_tags),
        "furry_badge": furry_badge_details(profile["furry_badge"]),
        "has_photo": bool(photo_ids),
        "photos": [
            f"/api/profiles/{profile['telegram_id']}/photos/{index}"
            for index in range(len(photo_ids))
        ],
        "quiz_percent": rating["percent"] if rating else None,
        "quiz_title": _quiz_title_for_user(
            profile["telegram_id"],
            rating,
            admin_ids,
            bool(profile["quiz_show_title"]),
        ),
    }


def _chat_payload(chat, admin_ids=None):
    rating = get_quiz_rating(chat["other_user_id"])
    return {
        "id": chat["other_user_id"],
        "name": chat["name"],
        "age": chat["age"],
        "gender": chat["gender"],
        "city": chat["city"],
        "description": chat["description"] or "",
        "furry_badge": furry_badge_details(chat["furry_badge"]),
        "has_photo": bool(chat["photo_file_id"]),
        "last_message": chat["last_message"] or "",
        "last_message_at": chat["last_message_at"] or chat["created_at"],
        "unread_count": chat["unread_count"],
        "quiz_percent": rating["percent"] if rating else None,
        "quiz_title": _quiz_title_for_user(
            chat["other_user_id"],
            rating,
            admin_ids,
            bool(chat["quiz_show_title"]),
        ),
    }


def _json_error(message, status):
    return web.json_response({"error": message}, status=status)


def _read_private_locations():
    try:
        contents = PRIVATE_LOCATION_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    locations = json.loads(contents)
    if not isinstance(locations, dict):
        raise ValueError("Private location data must be a JSON object")
    return locations


def _write_private_locations(locations):
    PRIVATE_LOCATION_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(PRIVATE_LOCATION_FILE.parent, 0o700)
    file_descriptor, temporary_path = tempfile.mkstemp(
        dir=PRIVATE_LOCATION_FILE.parent,
        prefix=".private-locations-",
    )
    try:
        if os.name == "posix":
            os.fchmod(file_descriptor, 0o600)
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as location_file:
            json.dump(locations, location_file, separators=(",", ":"))
        os.replace(temporary_path, PRIVATE_LOCATION_FILE)
        if os.name == "posix":
            os.chmod(PRIVATE_LOCATION_FILE, 0o600)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


async def _save_private_location(user_id, latitude, longitude):
    async with _LOCATION_FILE_LOCK:
        locations = _read_private_locations()
        locations[str(user_id)] = {
            "latitude": latitude,
            "longitude": longitude,
        }
        _write_private_locations(locations)


async def _remove_private_location(user_id):
    async with _LOCATION_FILE_LOCK:
        locations = _read_private_locations()
        if str(user_id) not in locations:
            return False
        del locations[str(user_id)]
        if locations:
            _write_private_locations(locations)
        else:
            PRIVATE_LOCATION_FILE.unlink(missing_ok=True)
        return True


async def _reverse_geocode_city(latitude, longitude):
    global _LAST_GEOCODING_REQUEST
    async with _GEOCODING_LOCK:
        loop = asyncio.get_running_loop()
        wait_seconds = 1.0 - (loop.time() - _LAST_GEOCODING_REQUEST)
        if wait_seconds > 0:
            await asyncio.sleep(wait_seconds)
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(
            timeout=timeout,
            headers={"User-Agent": "ShueDatingMiniApp/1.0"},
        ) as session:
            async with session.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "zoom": 10,
                    "lat": latitude,
                    "lon": longitude,
                    "accept-language": "ru",
                },
            ) as response:
                _LAST_GEOCODING_REQUEST = loop.time()
                if response.status != 200:
                    raise RuntimeError(
                        f"OpenStreetMap reverse geocoding returned HTTP {response.status}"
                    )
                result = await response.json()
        if not isinstance(result, dict):
            raise RuntimeError("OpenStreetMap returned an invalid response")
        address = result.get("address", {})
        if not isinstance(address, dict):
            raise LookupError("No city was found for these coordinates")
        for key in ("city", "town", "village", "municipality"):
            city = address.get(key)
            if isinstance(city, str) and city.strip():
                return city.strip()[:100]
        raise LookupError("No city was found for these coordinates")


def create_miniapp_app(bot, bot_token, admin_id=None):
    admin_ids = _normalize_admin_ids(admin_id)

    @web.middleware
    async def telegram_auth_middleware(request, handler):
        if request.path in {
            "/",
            "/app.js",
            "/style.css",
            "/vintage-panel-frame.svg",
            "/vintage-wave-frame.svg",
            "/vintage-chat-row-frame.svg",
            "/healthz",
            "/legal",
        } or request.path.startswith(("/fonts/", "/badges/furry/")):
            return await handler(request)
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("tma "):
            return _json_error("Open this app from Telegram.", 401)
        try:
            telegram_user = validate_init_data(
                authorization[4:],
                bot_token,
            )
        except ValueError:
            logging.warning("Rejected invalid Telegram Mini App initData")
            return _json_error("Telegram authorization expired. Reopen the app.", 401)
        request["telegram_user"] = telegram_user
        request["telegram_id"] = telegram_user["id"]
        touch_user_activity(request["telegram_id"])
        if request["telegram_id"] not in admin_ids:
            record_bot_user_seen(request["telegram_id"])
        if request["telegram_id"] not in admin_ids:
            ban = get_user_ban(request["telegram_id"])
            if ban:
                expiry = (
                    f"до {ban['expires_at']} UTC"
                    if ban["expires_at"]
                    else "навсегда"
                )
                reason = f"\nПричина: {ban['reason']}" if ban["reason"] else ""
                return _json_error(
                    f"Доступ к приложению заблокирован {expiry}.{reason}",
                    403,
                )
        return await handler(request)

    app = web.Application(
        middlewares=[telegram_auth_middleware],
        client_max_size=MAX_CHAT_MEDIA_SIZE + 64 * 1024,
    )

    def static_file(path):
        return web.FileResponse(
            MINIAPP_DIR / path,
            headers={"Cache-Control": "no-store"},
        )

    async def font_asset(request):
        filename = request.match_info["filename"]
        font_directory = (MINIAPP_DIR / "fonts").resolve()
        font_path = (font_directory / filename).resolve()
        if (
            font_path.parent != font_directory
            or not font_path.is_file()
            or font_path.suffix.lower() not in {".otf", ".ttf", ".woff2"}
        ):
            raise web.HTTPNotFound()
        return web.FileResponse(
            font_path,
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    async def furry_badge_asset(request):
        badge = furry_badge_details(request.match_info["badge_id"])
        if not badge:
            raise web.HTTPNotFound()
        return web.FileResponse(
            MINIAPP_DIR / "badges" / "furry" / badge["filename"],
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    async def index(_request):
        return static_file("index.html")

    async def script(_request):
        return static_file("app.js")

    async def styles(_request):
        return static_file("style.css")

    async def vintage_panel_frame(_request):
        return static_file("vintage-panel-frame.svg")

    async def vintage_wave_frame(_request):
        return static_file("vintage-wave-frame.svg")

    async def vintage_chat_row_frame(_request):
        return static_file("vintage-chat-row-frame.svg")

    async def legal(_request):
        return static_file("legal.html")

    async def health(_request):
        return web.json_response({"status": "ok"})

    async def suggest_city_from_location(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("Valid location coordinates are required.", 400)
        if not isinstance(payload, dict) or set(payload) != {
            "latitude",
            "longitude",
        }:
            return _json_error("Latitude and longitude are required.", 400)
        latitude = payload["latitude"]
        longitude = payload["longitude"]
        if (
            type(latitude) not in (int, float)
            or type(longitude) not in (int, float)
            or not math.isfinite(latitude)
            or not math.isfinite(longitude)
            or not -90 <= latitude <= 90
            or not -180 <= longitude <= 180
        ):
            return _json_error("Location coordinates are invalid.", 400)
        try:
            await _save_private_location(user_id, latitude, longitude)
            city = await _reverse_geocode_city(latitude, longitude)
        except (
            OSError,
            ValueError,
            RuntimeError,
            LookupError,
            aiohttp.ClientError,
            asyncio.TimeoutError,
        ):
            logging.exception("Could not suggest a city from Mini App location")
            return _json_error(
                "Не удалось определить город. Попробуй позже или введи его вручную.",
                502,
            )
        return web.json_response({"city": city})

    async def delete_saved_location(request):
        try:
            deleted = await _remove_private_location(request["telegram_id"])
        except (OSError, ValueError):
            logging.exception("Could not delete saved Mini App location")
            return _json_error("Не удалось удалить сохранённые координаты.", 500)
        return web.json_response({"deleted": deleted})

    async def me(request):
        user = get_user(request["telegram_id"])
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        quiz_status = quiz_account_status(
            user["telegram_id"],
            _current_quiz_month(),
            is_admin=user["telegram_id"] in admin_ids,
        )
        best_result = get_quiz_best_result(user["telegram_id"])
        rating = get_quiz_rating(user["telegram_id"])
        return web.json_response(
            {
                **_profile_payload(user, admin_ids),
                "is_admin": user["telegram_id"] in admin_ids,
                "search_gender": user["search_gender"],
                "search_age_min": user["search_age_min"],
                "search_age_max": user["search_age_max"],
                "match_count": len(get_matches(user["telegram_id"])),
                "like_count": user["total_likes_received"],
                "is_active": bool(user["is_active"]),
                "notify_likes": bool(user["notify_likes"]),
                "notify_matches": bool(user["notify_matches"]),
                "notify_messages": bool(user["notify_messages"]),
                "banned_words": user["banned_words"] or "",
                "quiz_attempts_remaining": quiz_status["attempts_remaining"],
                "quiz_show_title": quiz_status["show_title"],
                "quiz_percent": rating["percent"] if rating else None,
                "quiz_title": _quiz_title_for_user(
                    user["telegram_id"],
                    rating,
                    admin_ids,
                    quiz_status["show_title"],
                ),
                "quiz_unlimited_attempts": quiz_status["unlimited_attempts"],
                "quiz_best_score": best_result["score"] if best_result else None,
                "quiz_total_questions": (
                    best_result["total_questions"] if best_result else None
                ),
            }
        )

    async def create_me(request):
        user_id = request["telegram_id"]
        if get_user(user_id):
            return _json_error("Profile already exists.", 409)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("A valid profile is required.", 400)
        expected_fields = {
            "name",
            "age",
            "gender",
            "city",
            "search_gender",
            "search_age_min",
            "search_age_max",
            "description",
            "profile_tags",
        }
        if not isinstance(payload, dict) or set(payload) != expected_fields:
            return _json_error("All profile fields are required.", 400)
        name = payload["name"]
        age = payload["age"]
        gender = payload["gender"]
        city = payload["city"]
        search_gender = payload["search_gender"]
        age_min = payload["search_age_min"]
        age_max = payload["search_age_max"]
        description = payload["description"]
        if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
            return _json_error("Name must contain 2 to 100 characters.", 400)
        if type(age) is not int or not 18 <= age <= 100:
            return _json_error("Age must be between 18 and 100.", 400)
        if not isinstance(gender, str) or gender not in {"male", "female"}:
            return _json_error("Gender must be male or female.", 400)
        if not isinstance(city, str) or not 2 <= len(city.strip()) <= 100:
            return _json_error("City must contain 2 to 100 characters.", 400)
        if not isinstance(search_gender, str) or search_gender not in {
            "male",
            "female",
            "all",
        }:
            return _json_error("Search gender must be male, female, or all.", 400)
        if type(age_min) is not int or type(age_max) is not int:
            return _json_error("Search ages must be whole numbers.", 400)
        if (
            not 18 <= age_min <= 100
            or not 18 <= age_max <= 100
            or age_max < age_min
        ):
            return _json_error("Search ages must be between 18 and 100.", 400)
        if not isinstance(description, str) or len(description.strip()) > 1000:
            return _json_error("Description can contain up to 1000 characters.", 400)
        try:
            profile_tags = normalize_profile_tags(payload["profile_tags"])
        except ValueError as error:
            return _json_error(str(error), 400)
        try:
            create_user(
                telegram_id=user_id,
                name=name.strip(),
                age=age,
                gender=gender,
                city=city.strip(),
                search_gender=search_gender,
                search_age_min=age_min,
                search_age_max=age_max,
                photo_file_id=None,
                description=description.strip(),
                photo_file_ids=[],
                profile_tags=profile_tags,
            )
        except sqlite3.IntegrityError:
            if get_user(user_id):
                return _json_error("Profile already exists.", 409)
            raise
        return web.json_response(
            _profile_payload(get_user(user_id), admin_ids),
            status=201,
        )

    async def feed(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        board = request.query.get("board", "all")
        if not isinstance(board, str) or board not in FEED_BOARDS:
            return _json_error("Unknown feed board.", 400)
        posts = get_feed_posts(user_id, board)
        serialized_posts = []
        for post in posts:
            post_data = dict(post)
            is_anonymous = bool(post_data["is_anonymous"])
            post_data["is_own"] = post_data["author_id"] == user_id
            post_data["is_anonymous"] = is_anonymous
            post_data["has_photo"] = (
                not is_anonymous and bool(get_profile_photo_ids(post))
            )
            post_data["furry_badge"] = (
                None
                if is_anonymous
                else furry_badge_details(post_data["furry_badge"])
            )
            if is_anonymous:
                post_data["quiz_title"] = None
                post_data["quiz_percent"] = None
            else:
                rating = (
                    {"percent": post_data["quiz_percent"]}
                    if post_data["quiz_percent"] is not None
                    else None
                )
                post_data["quiz_title"] = _quiz_title_for_user(
                    post_data["author_id"],
                    rating,
                    admin_ids,
                    bool(post_data["quiz_show_title"]),
                )
            post_data.pop("photo_file_id", None)
            post_data.pop("photo_file_ids", None)
            post_data.pop("quiz_show_title", None)
            if is_anonymous:
                post_data["author_id"] = None
                post_data["author_name"] = "Аноним"
                post_data["author_gender"] = None
            serialized_posts.append(post_data)
        return web.json_response(
            {
                "board": board,
                "posts": serialized_posts,
            }
        )

    async def create_feed_post_endpoint(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("A valid post is required.", 400)
        if not isinstance(payload, dict):
            return _json_error("A valid post is required.", 400)
        board = payload.get("board")
        content = payload.get("content")
        is_anonymous = payload.get("is_anonymous", False)
        if not isinstance(board, str) or board not in FEED_BOARDS:
            return _json_error("Choose a valid feed board.", 400)
        if type(is_anonymous) is not bool:
            return _json_error("Choose whether the post is anonymous.", 400)
        if board == "boys" and user["gender"] != "male":
            return _json_error("Only men can publish on the boys board.", 403)
        if board == "girls" and user["gender"] != "female":
            return _json_error("Only women can publish on the girls board.", 403)
        if not isinstance(content, str) or not content.strip():
            return _json_error("Post text cannot be empty.", 400)
        content = content.strip()
        if len(content) > MAX_FEED_POST_LENGTH:
            return _json_error(
                f"Post text must be at most {MAX_FEED_POST_LENGTH} characters.",
                400,
            )
        post_id = create_feed_post(user_id, board, content, is_anonymous)
        return web.json_response({"id": post_id}, status=201)

    async def feed_comments(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        try:
            post_id = int(request.match_info["post_id"])
        except ValueError:
            return _json_error("Post not found.", 404)
        post = get_feed_post(post_id)
        if not post or is_blocked(user_id, post["author_id"]):
            return _json_error("Post not found.", 404)
        comments = []
        for comment in get_feed_comments(user_id, post_id):
            comment_data = dict(comment)
            is_anonymous = bool(comment_data["is_anonymous"])
            comment_data["is_anonymous"] = is_anonymous
            comment_data["is_own"] = comment_data["author_id"] == user_id
            comment_data["has_photo"] = (
                not is_anonymous and bool(get_profile_photo_ids(comment))
            )
            comment_data["furry_badge"] = (
                None
                if is_anonymous
                else furry_badge_details(comment_data["furry_badge"])
            )
            if is_anonymous:
                comment_data["quiz_title"] = None
                comment_data["quiz_percent"] = None
            else:
                rating = (
                    {"percent": comment_data["quiz_percent"]}
                    if comment_data["quiz_percent"] is not None
                    else None
                )
                comment_data["quiz_title"] = _quiz_title_for_user(
                    comment_data["author_id"],
                    rating,
                    admin_ids,
                    bool(comment_data["quiz_show_title"]),
                )
            comment_data.pop("photo_file_id", None)
            comment_data.pop("photo_file_ids", None)
            comment_data.pop("quiz_show_title", None)
            if is_anonymous:
                comment_data["author_id"] = None
                comment_data["author_name"] = "Аноним"
                comment_data["author_gender"] = None
            comments.append(comment_data)
        return web.json_response({"comments": comments})

    async def create_feed_comment_endpoint(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        try:
            post_id = int(request.match_info["post_id"])
            payload = await request.json()
        except (ValueError, TypeError, json.JSONDecodeError):
            return _json_error("A valid comment is required.", 400)
        post = get_feed_post(post_id)
        if not post or is_blocked(user_id, post["author_id"]):
            return _json_error("Post not found.", 404)
        if not isinstance(payload, dict):
            return _json_error("A valid comment is required.", 400)
        content = payload.get("content")
        is_anonymous = payload.get("is_anonymous", False)
        if type(is_anonymous) is not bool:
            return _json_error("Choose whether the comment is anonymous.", 400)
        if not isinstance(content, str) or not content.strip():
            return _json_error("Comment text cannot be empty.", 400)
        content = content.strip()
        if len(content) > MAX_FEED_COMMENT_LENGTH:
            return _json_error(
                f"Comment text must be at most {MAX_FEED_COMMENT_LENGTH} characters.",
                400,
            )
        comment_id = create_feed_comment(
            user_id,
            post_id,
            content,
            is_anonymous,
        )
        return web.json_response({"id": comment_id}, status=201)

    async def delete_feed_post_endpoint(request):
        user_id = request["telegram_id"]
        try:
            post_id = int(request.match_info["post_id"])
        except ValueError:
            return _json_error("Post not found.", 404)
        if not delete_feed_post(
            post_id,
            user_id,
            is_admin=user_id in admin_ids,
        ):
            return _json_error("Post not found.", 404)
        return web.json_response({"deleted": True})

    async def delete_feed_comment_endpoint(request):
        user_id = request["telegram_id"]
        try:
            comment_id = int(request.match_info["comment_id"])
        except ValueError:
            return _json_error("Comment not found.", 404)
        if not delete_feed_comment(
            comment_id,
            user_id,
            is_admin=user_id in admin_ids,
        ):
            return _json_error("Comment not found.", 404)
        return web.json_response({"deleted": True})

    async def quiz_status(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        account = quiz_account_status(
            user_id,
            _current_quiz_month(),
            is_admin=user_id in admin_ids,
        )
        best = get_quiz_best_result(user_id)
        rating = get_quiz_rating(user_id)
        return web.json_response(
            {
                **account,
                "best_score": best["score"] if best else None,
                "total_questions": best["total_questions"] if best else None,
                "percent": rating["percent"] if rating else None,
                "title": _quiz_title_for_user(
                    user_id,
                    rating,
                    admin_ids,
                    account["show_title"],
                ),
                "has_result": best is not None,
                "question_count": MAX_QUIZ_QUESTIONS,
            }
        )

    async def quiz_start(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        questions = []
        for source in QUESTIONS:
            options = [
                {"id": option_id, "text": text}
                for option_id, text in source["options"]
            ]
            random.shuffle(options)
            questions.append(
                {
                    "id": source["id"],
                    "question": source["question"],
                    "options": options,
                    "correct": source["correct"],
                }
            )
        random.shuffle(questions)
        session_id = secrets.token_urlsafe(24)
        attempts_remaining = start_quiz_session(
            user_id,
            session_id,
            json.dumps(questions, ensure_ascii=False),
            _current_quiz_month(),
            is_admin=user_id in admin_ids,
        )
        if attempts_remaining is None:
            return _json_error("Profile not found.", 404)
        if not attempts_remaining["started"]:
            return web.json_response(
                {"error": "Попыток пока нет. Новая попытка появится первого числа месяца."},
                status=409,
            )
        return web.json_response(
            {
                "session_id": session_id,
                "attempts_remaining": attempts_remaining["attempts_remaining"],
                "unlimited_attempts": attempts_remaining["unlimited_attempts"],
                "questions": [
                    {
                        "id": question["id"],
                        "question": question["question"],
                        "options": question["options"],
                    }
                    for question in questions
                ],
            }
        )

    async def quiz_submit(request):
        user_id = request["telegram_id"]
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("Valid quiz answers are required.", 400)
        if not isinstance(payload, dict):
            return _json_error("Valid quiz answers are required.", 400)
        session_id = payload.get("session_id")
        answers = payload.get("answers")
        if (
            not isinstance(session_id, str)
            or not isinstance(answers, dict)
            or len(session_id) > 100
            or any(
                not isinstance(question_id, str)
                or not isinstance(option_id, str)
                for question_id, option_id in answers.items()
            )
        ):
            return _json_error("Valid quiz answers are required.", 400)
        connection = get_connection()
        try:
            row = connection.execute(
                """
                SELECT questions_json
                FROM quiz_sessions
                WHERE session_id = ? AND user_id = ?
                """,
                (session_id, user_id),
            ).fetchone()
        finally:
            connection.close()
        if not row:
            return _json_error("Quiz session expired or already submitted.", 404)
        questions = json.loads(row["questions_json"])
        expected_ids = {question["id"] for question in questions}
        if set(answers) != expected_ids:
            return _json_error("Answer every question before submitting.", 400)
        if any(
            answer not in {option["id"] for option in question["options"]}
            for question in questions
            for answer in (answers[question["id"]],)
        ):
            return _json_error("One or more answers are invalid.", 400)
        score = sum(
            answers[question["id"]] == question["correct"]
            for question in questions
        )
        best = finish_quiz_session(
            session_id,
            user_id,
            score,
            len(questions),
        )
        if not best:
            return _json_error("Quiz session expired or already submitted.", 404)
        best_percent = best["percent"]
        return web.json_response(
            {
                "score": score,
                "total_questions": len(questions),
                "percent": round(100 * score / len(questions)),
                "best_score": best["score"],
                "best_percent": best_percent,
                "title": _quiz_title_for_user(
                    user_id,
                    {"percent": round(100 * score / len(questions))},
                    admin_ids,
                ),
                "best_title": _quiz_title_for_user(
                    user_id,
                    {"percent": best_percent},
                    admin_ids,
                ),
            }
        )

    async def quiz_leaderboard(request):
        gender = request.query.get("gender", "all")
        if gender not in {"all", "male", "female"}:
            return _json_error("Gender must be all, male or female.", 400)
        entries = get_quiz_leaderboard(
            None if gender == "all" else gender,
            excluded_user_id=admin_ids,
        )
        return web.json_response(
            {
                "entries": [
                    {
                        "rank": rank,
                        "id": entry["telegram_id"],
                        "name": entry["name"],
                        "furry_badge": furry_badge_details(entry["furry_badge"]),
                        "gender": entry["gender"],
                        "percent": entry["percent"],
                        "score": entry["score"],
                        "total_questions": entry["total_questions"],
                        "title": (
                            quiz_title(entry["percent"])["name"]
                            if entry["quiz_show_title"]
                            else None
                        ),
                        "title_class": (
                            quiz_title(entry["percent"])["class"]
                            if entry["quiz_show_title"]
                            else None
                        ),
                    }
                    for rank, entry in enumerate(entries, start=1)
                ]
            }
        )

    async def quiz_delete_result(request):
        delete_quiz_results(request["telegram_id"])
        return web.json_response({"deleted": True})

    async def quiz_title_setting(request):
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("A valid title visibility setting is required.", 400)
        if not isinstance(payload, dict) or type(payload.get("visible")) is not bool:
            return _json_error("visible must be true or false.", 400)
        if not update_quiz_title_visibility(
            request["telegram_id"],
            payload["visible"],
        ):
            return _json_error("Profile not found.", 404)
        return web.json_response({"show_title": payload["visible"]})

    async def update_me(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("A valid profile is required.", 400)
        required_fields = {"name", "city", "description"}
        if (
            not isinstance(payload, dict)
            or not required_fields.issubset(payload)
            or set(payload) - required_fields - {"profile_tags"}
        ):
            return _json_error(
                "Name, city, and description are required.", 400
            )
        name = payload["name"]
        city = payload["city"]
        description = payload["description"]
        if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
            return _json_error("Name must contain 2 to 100 characters.", 400)
        if not isinstance(city, str) or not 2 <= len(city.strip()) <= 100:
            return _json_error("City must contain 2 to 100 characters.", 400)
        if not isinstance(description, str) or len(description.strip()) > 1000:
            return _json_error("Description can contain up to 1000 characters.", 400)
        try:
            profile_tags = normalize_profile_tags(
                payload.get(
                    "profile_tags",
                    json.loads(user["profile_tags"] or "[]"),
                )
            )
        except ValueError as error:
            return _json_error(str(error), 400)
        if not update_profile_fields(
            user_id,
            name.strip(),
            city.strip(),
            description.strip(),
            profile_tags,
        ):
            return _json_error("Profile not found.", 404)
        return web.json_response(_profile_payload(get_user(user_id), admin_ids))

    async def profile_tag_catalog(_request):
        return web.json_response(
            {
                "categories": [
                    {
                        "id": category["id"],
                        "name": category["name"],
                        "tags": [
                            {
                                "id": f"{category['id']}:{index}",
                                "label": label,
                            }
                            for index, label in enumerate(category["tags"])
                        ],
                    }
                    for category in PROFILE_TAG_CATEGORIES
                ]
            }
        )

    async def update_search(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("Valid search settings are required.", 400)
        if not isinstance(payload, dict) or set(payload) != {
            "search_gender",
            "search_age_min",
            "search_age_max",
        }:
            return _json_error(
                "Gender and minimum and maximum ages are required.", 400
            )
        search_gender = payload["search_gender"]
        age_min = payload["search_age_min"]
        age_max = payload["search_age_max"]
        if not isinstance(search_gender, str) or search_gender not in {
            "male",
            "female",
            "all",
        }:
            return _json_error("Gender must be male, female, or all.", 400)
        if type(age_min) is not int or type(age_max) is not int:
            return _json_error("Ages must be whole numbers.", 400)
        if not 18 <= age_min <= 100 or not 18 <= age_max <= 100:
            return _json_error("Ages must be between 18 and 100.", 400)
        if age_max < age_min:
            return _json_error("Maximum age cannot be less than minimum age.", 400)
        update_search_settings(user_id, search_gender, age_min, age_max)
        return web.json_response(
            {
                "search_gender": search_gender,
                "search_age_min": age_min,
                "search_age_max": age_max,
            }
        )

    async def update_profile_preferences_endpoint(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("Valid profile preferences are required.", 400)
        expected_fields = {
            "notify_likes",
            "notify_matches",
            "notify_messages",
            "banned_words",
        }
        if not isinstance(payload, dict) or set(payload) != expected_fields:
            return _json_error("All notification and ban-word settings are required.", 400)
        if any(type(payload[field]) is not bool for field in (
            "notify_likes",
            "notify_matches",
            "notify_messages",
        )):
            return _json_error("Notification settings must be true or false.", 400)
        banned_words = payload["banned_words"]
        if not isinstance(banned_words, str) or len(banned_words) > 1000:
            return _json_error("Ban-word list must not exceed 1000 characters.", 400)
        words = []
        seen_words = set()
        for line in banned_words.splitlines():
            word = " ".join(line.split())
            if not word:
                continue
            if len(word) > 100:
                return _json_error("Each ban word or phrase must be at most 100 characters.", 400)
            normalized = word.casefold()
            if normalized not in seen_words:
                seen_words.add(normalized)
                words.append(word)
        normalized_words = "\n".join(words)
        if not update_profile_preferences(
            user_id,
            payload["notify_likes"],
            payload["notify_matches"],
            payload["notify_messages"],
            normalized_words,
        ):
            return _json_error("Profile not found.", 404)
        return web.json_response(
            {
                "notify_likes": payload["notify_likes"],
                "notify_matches": payload["notify_matches"],
                "notify_messages": payload["notify_messages"],
                "banned_words": normalized_words,
            }
        )

    async def update_account_status(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Profile not found.", 404)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("A valid active status is required.", 400)
        if not isinstance(payload, dict) or type(payload.get("is_active")) is not bool:
            return _json_error("is_active must be true or false.", 400)
        if not update_profile_active(user_id, payload["is_active"]):
            return _json_error("Profile not found.", 404)
        return web.json_response({"is_active": payload["is_active"]})

    async def delete_account(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Profile not found.", 404)
        try:
            await _remove_private_location(user_id)
        except (OSError, ValueError):
            logging.exception("Could not remove private location before account deletion")
            return _json_error("Profile could not be deleted.", 500)
        former_matches = get_matches(user_id)
        if not delete_user(user_id):
            return _json_error("Profile could not be deleted.", 500)
        for match in former_matches:
            partner_id = match["other_user_id"]
            try:
                await bot.send_message(
                    partner_id,
                    "Профиль собеседника удалён. Мэтч и переписка в приложении больше недоступны.",
                )
            except TelegramAPIError:
                logging.exception(
                    "Failed to notify user about deleted Mini App profile"
                )
        return web.json_response({"deleted": True})

    async def discover(request):
        user = get_user(request["telegram_id"])
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        profile = get_next_profile(
            telegram_id=user["telegram_id"],
            city=user["city"],
            search_gender=user["search_gender"],
            age_min=user["search_age_min"],
            age_max=user["search_age_max"],
        )
        if not profile:
            return web.json_response({"profile": None})
        add_view(user["telegram_id"], profile["telegram_id"])
        return web.json_response({"profile": _profile_payload(profile, admin_ids)})

    async def profile_photo(request):
        try:
            profile_id = int(request.match_info["profile_id"])
            photo_index = int(request.match_info.get("photo_index", 0))
        except ValueError:
            raise web.HTTPNotFound()
        user_id = request["telegram_id"]
        profile = get_user(profile_id)
        photo_ids = get_profile_photo_ids(profile) if profile else []
        if (
            not profile
            or photo_index < 0
            or photo_index >= len(photo_ids)
            or (user_id not in admin_ids and is_blocked(user_id, profile_id))
            or (
                user_id not in admin_ids
                and profile_id != user_id
                and not has_viewed(user_id, profile_id)
                and not get_match(user_id, profile_id)
                and not has_like(profile_id, user_id)
                and not has_like(user_id, profile_id)
                and not has_public_feed_post(profile_id)
                and not has_anonymous_profile_reveal(user_id, profile_id)
            )
        ):
            raise web.HTTPNotFound()
        try:
            for attempt in range(2):
                try:
                    telegram_file = await bot.get_file(photo_ids[photo_index])
                    image = BytesIO()
                    await bot.download_file(
                        telegram_file.file_path,
                        destination=image,
                    )
                    break
                except TelegramNetworkError:
                    if attempt == 1:
                        raise
                    await asyncio.sleep(0.25)
        except TelegramAPIError:
            logging.exception("Failed to retrieve Mini App profile photo")
            raise web.HTTPBadGateway(text="Could not load profile photo")
        return web.Response(
            body=image.getvalue(),
            content_type="image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )

    async def public_profile(request):
        user_id = request["telegram_id"]
        try:
            profile_id = int(request.match_info["profile_id"])
        except ValueError:
            return _json_error("Profile not found.", 404)
        profile = get_user(profile_id)
        if (
            not profile
            or profile_id == user_id
            or (user_id not in admin_ids and is_blocked(user_id, profile_id))
        ):
            return _json_error("Profile not found.", 404)
        add_view(user_id, profile_id)
        return web.json_response(
            {
                "profile": {
                    **_profile_payload(profile, admin_ids),
                    "is_admin": profile_id in admin_ids,
                }
            }
        )

    async def admin_reports(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        banned_ids = {
            ban["telegram_id"] for ban in get_active_user_bans()
        }
        reports = [
            {
                **dict(report),
                "is_banned": report["reported_id"] in banned_ids,
                "is_admin": report["reported_id"] in admin_ids,
            }
            for report in get_reports()
        ]
        return web.json_response(
            {"reports": reports}
        )

    async def dismiss_admin_report(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        try:
            report_id = int(request.match_info["report_id"])
        except ValueError:
            return _json_error("Report not found.", 404)
        if not dismiss_report(
            report_id,
            dismissed_by=request["telegram_id"],
        ):
            return _json_error("Pending report not found.", 404)
        return web.json_response({"dismissed": True})

    async def admin_bans(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        return web.json_response(
            {"bans": [dict(ban) for ban in get_active_user_bans()]}
        )

    async def admin_statistics(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        start_value = request.query.get("start_date", "")
        end_value = request.query.get("end_date", "")
        try:
            start_date = datetime.strptime(start_value, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_value, "%Y-%m-%d").date()
        except ValueError:
            return _json_error(
                "Choose valid start_date and end_date values (YYYY-MM-DD).",
                400,
            )
        if start_date.isoformat() != start_value or end_date.isoformat() != end_value:
            return _json_error(
                "Choose valid start_date and end_date values (YYYY-MM-DD).",
                400,
            )
        if start_date > end_date:
            return _json_error("Start date must not be after end date.", 400)
        statistics = get_bot_statistics(
            start_date.isoformat(),
            end_date.isoformat(),
        )
        return web.json_response(
            {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                **statistics,
            }
        )

    async def admin_history(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        raw_before_id = request.query.get("before_id")
        try:
            before_id = int(raw_before_id) if raw_before_id is not None else None
        except ValueError:
            return _json_error("History cursor must be a positive integer.", 400)
        if before_id is not None and before_id <= 0:
            return _json_error("History cursor must be a positive integer.", 400)

        page_size = 50
        history = get_admin_action_history(
            page_size + 1,
            before_id=before_id,
        )
        has_more = len(history) > page_size
        history = history[:page_size]
        return web.json_response(
            {
                "history": history,
                "has_more": has_more,
                "next_before_id": history[-1]["id"] if has_more else None,
            }
        )

    async def admin_support_requests(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        requests = [
            {
                **dict(support_request),
                "user_name": (
                    support_request["user_name"]
                    or f"Пользователь #{support_request['user_id']}"
                ),
            }
            for support_request in get_support_requests()
        ]
        return web.json_response({"requests": requests})

    async def create_support_request_endpoint(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        request_id = create_support_request(user_id)
        return web.json_response({"request_id": request_id}, status=201)

    async def support_request_messages(request):
        user_id = request["telegram_id"]
        try:
            request_id = int(request.match_info["request_id"])
        except ValueError:
            return _json_error("Support request not found.", 404)
        support_request = get_support_request(request_id)
        if not support_request:
            return _json_error("Support request not found.", 404)
        is_admin = user_id in admin_ids
        if not is_admin and (
            support_request["user_id"] != user_id
            or support_request["status"] != "open"
        ):
            return _json_error("Support request is no longer available.", 404)

        mark_support_messages_read(request_id, user_id, is_admin)
        return web.json_response(
            {
                "request": {
                    "id": request_id,
                    "user_id": support_request["user_id"],
                    "user_name": (
                        support_request["user_name"]
                        or f"Пользователь #{support_request['user_id']}"
                    ),
                    "status": support_request["status"],
                },
                "messages": [
                    {
                        "id": message["id"],
                        "sender_id": message["sender_id"],
                        "text": message["text"],
                        "created_at": message["created_at"],
                    }
                    for message in get_support_messages(request_id)
                ],
            }
        )

    async def send_support_message(request):
        user_id = request["telegram_id"]
        try:
            request_id = int(request.match_info["request_id"])
            payload = await request.json()
            text = payload["text"].strip()
        except (
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
            AttributeError,
        ):
            return _json_error("A valid support message is required.", 400)
        if not text or len(text) > MAX_CHAT_MESSAGE_LENGTH:
            return _json_error(
                f"Message must contain 1 to {MAX_CHAT_MESSAGE_LENGTH} characters.",
                400,
            )
        support_request = get_support_request(request_id)
        if not support_request or support_request["status"] != "open":
            return _json_error("Support request is no longer available.", 404)
        if user_id not in admin_ids and support_request["user_id"] != user_id:
            return _json_error("Support request is no longer available.", 404)
        message = add_support_message(request_id, user_id, text)
        if not message:
            return _json_error("Support request is no longer available.", 404)
        failed_admin_ids = []
        if user_id == message["user_id"]:
            sender = get_user(user_id)
            sender_name = (
                sender["name"] if sender else f"Пользователь #{user_id}"
            )
            if not admin_ids or bot is None:
                logging.error(
                    "Could not notify administrators about support request %s: "
                    "no administrators or Telegram bot configured",
                    request_id,
                )
                failed_admin_ids.extend(admin_ids or [None])
            else:
                notification = (
                    f"💬 Новое сообщение в Обращении {request_id}\n\n"
                    f"Пользователь: {sender_name[:100]} (ID {user_id})\n\n"
                    f"{text[:3500]}"
                )
                for admin_id in sorted(admin_ids):
                    try:
                        await bot.send_message(admin_id, notification)
                    except TelegramAPIError:
                        logging.exception(
                            "Failed to notify admin %s about support request %s",
                            admin_id,
                            request_id,
                        )
                        failed_admin_ids.append(admin_id)
        response = {"message_id": message["message_id"]}
        if failed_admin_ids:
            response["notification_warning"] = (
                "Message saved, but administrators could not all be notified."
            )
        if user_id in admin_ids:
            try:
                await bot.send_message(
                    message["user_id"],
                    f"💬 Администратор ответил на Обращение {request_id}:\n\n{text}",
                )
            except TelegramAPIError:
                logging.exception(
                    "Failed to notify user %s about support request %s reply",
                    message["user_id"],
                    request_id,
                )
        return web.json_response(response, status=201)

    async def close_admin_support_request(request):
        user_id = request["telegram_id"]
        if user_id not in admin_ids:
            return _json_error("Admin access required.", 403)
        try:
            request_id = int(request.match_info["request_id"])
        except ValueError:
            return _json_error("Support request not found.", 404)
        if not close_support_request(request_id, user_id):
            return _json_error("Open support request not found.", 404)
        return web.json_response({"closed": True})

    async def create_admin_ban(request):
        admin_id = request["telegram_id"]
        if admin_id not in admin_ids:
            return _json_error("Admin access required.", 403)
        try:
            user_id = int(request.match_info["user_id"])
        except ValueError:
            return _json_error("User not found.", 404)
        if user_id in admin_ids:
            return _json_error("Администраторов нельзя блокировать.", 400)
        user = get_user(user_id)
        if not user:
            return _json_error("User not found.", 404)
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _json_error("Valid ban settings are required.", 400)
        if not isinstance(payload, dict):
            return _json_error("Valid ban settings are required.", 400)
        duration = payload.get("duration")
        reason = payload.get("reason", "")
        report_id = payload.get("report_id")
        if (
            not isinstance(duration, str)
            or duration not in ADMIN_BAN_DURATIONS_SECONDS
            or not isinstance(reason, str)
            or len(reason.strip()) > MAX_ADMIN_BAN_REASON_LENGTH
            or (
                report_id is not None
                and (
                    isinstance(report_id, bool)
                    or not isinstance(report_id, int)
                    or report_id <= 0
                )
            )
        ):
            return _json_error("Valid ban settings are required.", 400)

        report_notification = None
        report_reporter_id = None
        if report_id is not None:
            connection = get_connection()
            try:
                report_row = connection.execute(
                    """
                    SELECT reporter_id
                    FROM reports
                    WHERE id = ? AND reported_id = ? AND status = 'pending'
                    """,
                    (report_id, user_id),
                ).fetchone()
                if report_row:
                    report_reporter_id = report_row["reporter_id"]
            finally:
                connection.close()
            report_notification = (
                f"Ваша жалоба на пользователя {user['name']} рассмотрена. "
                f"Пользователь заблокирован "
                f"{ADMIN_BAN_REPORT_DURATIONS[duration]}."
            )
        ban = create_user_ban(
            user_id,
            admin_id,
            reason.strip(),
            ADMIN_BAN_DURATIONS_SECONDS[duration],
            report_id=report_id,
            report_notification=report_notification,
        )
        if ban is None:
            return _json_error("Pending report not found.", 404)
        expiry = (
            f"до {ban['expires_at']} UTC"
            if ban["expires_at"]
            else "навсегда"
        )
        notice = f"🚫 Доступ к боту и приложению заблокирован {expiry}."
        if ban["reason"]:
            notice += f"\nПричина: {ban['reason']}"
        try:
            await bot.send_message(user_id, notice)
        except TelegramForbiddenError:
            logging.info(
                "Could not notify user %s about admin ban: bot is blocked",
                user_id,
            )
        except TelegramAPIError:
            logging.exception(
                "Could not notify user %s about admin ban",
                user_id,
            )
        if report_reporter_id is not None:
            try:
                await bot.send_message(
                    report_reporter_id,
                    "✅ По вашей жалобе пользователь "
                    f"{user['name'][:100]} был заблокирован "
                    f"{ADMIN_BAN_REPORT_DURATIONS[duration]}.",
                )
            except TelegramAPIError:
                logging.exception(
                    "Could not notify reporting user %s about admin ban",
                    report_reporter_id,
                )
        return web.json_response(
            {"banned": True, "report_resolved": report_id is not None}
        )

    async def remove_admin_ban(request):
        if request["telegram_id"] not in admin_ids:
            return _json_error("Admin access required.", 403)
        try:
            user_id = int(request.match_info["user_id"])
        except ValueError:
            return _json_error("User not found.", 404)
        if not remove_user_ban(
            user_id,
            removed_by=request["telegram_id"],
        ):
            return _json_error("Active ban not found.", 404)
        try:
            await bot.send_message(
                user_id,
                "✅ Блокировка снята. Доступ к боту и приложению восстановлен.",
            )
        except TelegramForbiddenError:
            logging.info(
                "Could not notify user %s about removed admin ban: bot is blocked",
                user_id,
            )
        except TelegramAPIError:
            logging.exception(
                "Could not notify user %s about removed admin ban",
                user_id,
            )
        return web.json_response({"unbanned": True})

    async def profile_action(request):
        user_id = request["telegram_id"]
        try:
            profile_id = int(request.match_info["profile_id"])
        except ValueError:
            return _json_error("Profile not found.", 404)
        if profile_id == user_id or not get_user(profile_id):
            return _json_error("Profile not found.", 404)
        action = request.match_info["action"]
        if action == "block":
            add_block(user_id, profile_id)
            return web.json_response({"blocked": True})
        if action == "report":
            try:
                payload = await request.json()
            except (ValueError, json.JSONDecodeError):
                return _json_error("A valid report reason is required.", 400)
            if not isinstance(payload, dict):
                return _json_error("A valid report reason is required.", 400)
            reason_type = payload.get("reason_type")
            reason_details = payload.get("reason_details", "")
            if (
                not isinstance(reason_type, str)
                or reason_type not in REPORT_REASON_LABELS
                or not isinstance(reason_details, str)
                or len(reason_details.strip()) > MAX_REPORT_REASON_LENGTH
            ):
                return _json_error("A valid report reason is required.", 400)
            reason_details = reason_details.strip()
            if reason_type == "other" and not reason_details:
                return _json_error("Please describe the report reason.", 400)
            reason = REPORT_REASON_LABELS[reason_type]
            if reason_details:
                reason = f"{reason}: {reason_details}"

            add_report(user_id, profile_id, reason)
            if is_report_notified(user_id, profile_id):
                return web.json_response({"reported": True, "already_reported": True})
            reporter = get_user(user_id)
            reported = get_user(profile_id)
            notification_sent = bool(admin_ids) and bot is not None
            if not admin_ids:
                logging.error(
                    "Cannot notify administrators about report: no admins configured"
                )
            elif bot is None:
                logging.error(
                    "Cannot notify administrators about report: Telegram bot unavailable"
                )
            else:
                for admin_id in sorted(admin_ids):
                    try:
                        await bot.send_message(
                            admin_id,
                            "⚠️ Жалоба на анкету\n\n"
                            f"Отправитель ID {user_id}: {reporter['name'][:100]}\n"
                            f"Анкета ID {profile_id}: {reported['name'][:100]}\n"
                            f"Причина: {reason}",
                        )
                    except TelegramAPIError:
                        logging.exception(
                            "Failed to notify admin %s about Mini App report",
                            admin_id,
                        )
                        notification_sent = False
                if notification_sent:
                    mark_report_notified(user_id, profile_id)
            result = {"reported": True}
            if not notification_sent:
                result["notification_warning"] = (
                    "Report saved, but administrators could not all be notified."
                )
            return web.json_response(result)
        return _json_error("Unknown profile action.", 404)

    async def discover_decision(request):
        user_id = request["telegram_id"]
        try:
            payload = await request.json()
            profile_id = int(payload["profile_id"])
            action = payload["action"]
            like_message = payload.get("message", "")
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return _json_error("A valid profile_id and action are required.", 400)
        if action not in {"like", "skip"}:
            return _json_error("Action must be like or skip.", 400)
        if not isinstance(like_message, str) or len(like_message.strip()) > 500:
            return _json_error("A like message can contain up to 500 characters.", 400)
        like_message = like_message.strip()
        if profile_id == user_id or not has_viewed(user_id, profile_id):
            return _json_error("This profile is not available.", 404)
        profile = get_user(profile_id)
        if not profile or is_blocked(user_id, profile_id):
            return _json_error("This profile is not available.", 404)

        if action == "skip":
            add_skip(user_id, profile_id)
            return web.json_response({"matched": False})

        add_like(user_id, profile_id, like_message)
        matched = False
        if has_like(profile_id, user_id):
            new_match = create_match(user_id, profile_id)
            matched = True
            if new_match:
                sender = get_user(user_id)
                recipient_notification_enabled = bool(profile["notify_matches"])
                sender_notification_enabled = bool(sender and sender["notify_matches"])
                if recipient_notification_enabled:
                    try:
                        await bot.send_message(
                            profile_id,
                            f"💘 У вас мэтч с {sender['name'][:100]}! "
                            "Вы можете продолжить общение в боте или приложении.",
                        )
                    except TelegramAPIError:
                        logging.exception("Failed to notify matched recipient")
                if sender_notification_enabled:
                    try:
                        await bot.send_message(
                            user_id,
                            f"💘 У вас взаимная симпатия с {profile['name'][:100]}! "
                            "Вы можете продолжить общение в боте или приложении.",
                        )
                    except TelegramAPIError:
                        logging.exception("Failed to notify matched sender")
        else:
            await _notify_like(profile_id, user_id)
        return web.json_response({"matched": matched})

    async def incoming_likes(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        return web.json_response(
            {
                "profiles": [
                    {
                        **_profile_payload(profile, admin_ids),
                        "like_message": profile["like_message"] or "",
                    }
                    for profile in get_incoming_likes(user_id)
                ]
            }
        )

    async def respond_to_like(request):
        user_id = request["telegram_id"]
        try:
            payload = await request.json()
            profile_id = int(payload["profile_id"])
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            return _json_error("A valid profile_id is required.", 400)
        action = payload.get("action", "like")
        profile = get_user(profile_id)
        if (
            profile_id == user_id
            or not profile
            or not has_like(profile_id, user_id)
            or is_blocked(user_id, profile_id)
        ):
            return _json_error("This like is no longer available.", 404)
        if action == "skip":
            remove_like(profile_id, user_id)
            return web.json_response({"matched": False})
        if action != "like":
            return _json_error("Action must be like or skip.", 400)
        add_like(user_id, profile_id)
        new_match = create_match(user_id, profile_id)
        if new_match:
            sender = get_user(user_id)
            if profile["notify_matches"]:
                try:
                    await bot.send_message(
                        profile_id,
                        f"💘 У вас мэтч с {sender['name'][:100]}! "
                        "Вы можете продолжить общение в боте или приложении.",
                    )
                except TelegramAPIError:
                    logging.exception("Failed to notify matched recipient")
        if new_match and sender and sender["notify_matches"]:
            try:
                await bot.send_message(
                    user_id,
                    f"💘 У вас взаимная симпатия с {profile['name'][:100]}! "
                    "Вы можете продолжить общение в боте или приложении.",
                )
            except TelegramAPIError:
                logging.exception("Failed to notify matched sender")
        return web.json_response({"matched": True})

    async def notify_anonymous_user(user_id, text):
        try:
            await bot.send_message(user_id, text)
        except TelegramAPIError:
            logging.exception(
                "Could not send anonymous chat notification to user %s",
                user_id,
            )

    async def chats(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        ensure_system_welcome(user_id)
        system_chat = get_system_chat_summary(user_id)
        support_request = get_open_support_request(user_id)
        return web.json_response(
            {
                "system_chat": {
                    "name": "ШУЕ Знакомства",
                    "last_message": system_chat["last_message"],
                    "unread_count": system_chat["unread_count"],
                },
                "support_request": (
                    {
                        "id": support_request["id"],
                        "last_message": support_request["last_message"] or (
                            "Обращение создано"
                        ),
                        "unread_count": support_request["unread_count"],
                    }
                    if support_request
                    else None
                ),
                "support_unread_count": get_support_unread_count(
                    user_id,
                    is_admin=user_id in admin_ids,
                ),
                "chats": [
                    _chat_payload(chat, admin_ids)
                    for chat in get_matches(user_id, include_last_message=True)
                ],
                "anonymous_unread_count": get_anonymous_unread_count(user_id),
            }
        )

    async def anonymous_status(request):
        user = get_user(request["telegram_id"])
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        if not user["is_active"]:
            cancel_anonymous_search(user["telegram_id"])
            return _json_error("Activate your profile before searching.", 403)
        return web.json_response(
            get_anonymous_search_state(request["telegram_id"])
        )

    async def start_anonymous_search_endpoint(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        if not user["is_active"]:
            return _json_error("Activate your profile before searching.", 403)
        try:
            payload = await request.json()
        except (TypeError, json.JSONDecodeError):
            return _json_error("Valid anonymous chat preferences are required.", 400)
        if not isinstance(payload, dict) or set(payload) != {
            "gender",
            "age",
            "city",
        }:
            return _json_error("Gender, age, and city preferences are required.", 400)
        target_gender = payload["gender"]
        target_age = payload["age"]
        target_city = payload["city"]
        if not isinstance(target_gender, str) or target_gender not in {
            "male",
            "female",
            "all",
        }:
            return _json_error("Choose a valid gender preference.", 400)
        if target_age is not None and (
            type(target_age) is not int or not 18 <= target_age <= 100
        ):
            return _json_error("Choose an age between 18 and 100.", 400)
        if target_city is not None:
            if not isinstance(target_city, str) or len(target_city.strip()) > 100:
                return _json_error(
                    "City must contain no more than 100 characters.",
                    400,
                )
            target_city = target_city.strip() or None
        try:
            result = start_anonymous_search(
                user_id,
                target_gender,
                target_age,
                target_city,
            )
        except ValueError as error:
            return _json_error(str(error), 400)
        if result["status"] == "matched" and result.get("newly_matched"):
            message = (
                "🎭 Нашёлся собеседник для анонимного чата! "
                "Открой Mini App → «Чаты» → «Анонимно»."
            )
            await asyncio.gather(
                notify_anonymous_user(user_id, message),
                notify_anonymous_user(result["partner_id"], message),
            )
        return web.json_response(
            {
                "status": result["status"],
                "chat_id": result.get("chat_id"),
            }
        )

    async def cancel_anonymous_search_endpoint(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        cancel_anonymous_search(user_id)
        return web.json_response(get_anonymous_search_state(user_id))

    async def anonymous_chat_messages(request):
        user_id = request["telegram_id"]
        try:
            chat_id = int(request.match_info["chat_id"])
        except ValueError:
            return _json_error("Anonymous chat not found.", 404)
        chat = get_anonymous_chat(chat_id, user_id)
        if not chat:
            return _json_error("Anonymous chat is no longer available.", 404)
        partner = get_user(chat["partner_id"])
        if not partner or is_blocked(user_id, chat["partner_id"]):
            return _json_error("Anonymous chat is no longer available.", 404)
        messages = get_anonymous_messages(chat_id)
        mark_anonymous_messages_read(chat_id, user_id)
        partner_profile = (
            _profile_payload(partner, admin_ids)
            if chat["partner_profile_revealed"]
            else None
        )
        return web.json_response(
            {
                "chat_id": chat_id,
                "my_profile_revealed": bool(chat["my_profile_revealed"]),
                "partner_profile": partner_profile,
                "messages": [
                    {
                        "id": message["id"],
                        "is_own": message["sender_id"] == user_id,
                        "text": message["text"],
                        "created_at": message["created_at"],
                    }
                    for message in messages
                ],
            }
        )

    async def send_anonymous_chat_message(request):
        user_id = request["telegram_id"]
        try:
            chat_id = int(request.match_info["chat_id"])
            payload = await request.json()
            text = payload["text"].strip()
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, AttributeError):
            return _json_error("A valid anonymous chat message is required.", 400)
        if not text or len(text) > MAX_CHAT_MESSAGE_LENGTH:
            return _json_error(
                f"Message must contain 1 to {MAX_CHAT_MESSAGE_LENGTH} characters.",
                400,
            )
        chat = get_anonymous_chat(chat_id, user_id)
        if not chat or is_blocked(user_id, chat["partner_id"]):
            return _json_error("Anonymous chat is no longer available.", 404)
        if message_matches_banned_words(text, chat["partner_id"]):
            return web.json_response({"filtered": True})
        message = add_anonymous_message(chat_id, user_id, text)
        if not message:
            return _json_error("Anonymous chat is no longer available.", 404)
        partner = get_user(message["partner_id"])
        if partner and partner["notify_messages"]:
            await notify_anonymous_user(
                message["partner_id"],
                "💬 Новое сообщение в анонимном чате. "
                "Открой Mini App → «Чаты» → «Анонимно».",
            )
        return web.json_response(
            {"message_id": message["message_id"]},
            status=201,
        )

    async def reveal_anonymous_chat_profile(request):
        user_id = request["telegram_id"]
        try:
            chat_id = int(request.match_info["chat_id"])
        except ValueError:
            return _json_error("Anonymous chat not found.", 404)
        partner_id = reveal_anonymous_profile(chat_id, user_id)
        if partner_id is None:
            return _json_error("Anonymous chat is no longer available.", 404)
        await notify_anonymous_user(
            partner_id,
            "👤 Собеседник открыл тебе свой профиль в анонимном чате.",
        )
        return web.json_response({"my_profile_revealed": True})

    async def close_anonymous_chat_endpoint(request):
        user_id = request["telegram_id"]
        try:
            chat_id = int(request.match_info["chat_id"])
        except ValueError:
            return _json_error("Anonymous chat not found.", 404)
        partner_id = close_anonymous_chat(chat_id, user_id)
        if partner_id is None:
            return _json_error("Anonymous chat is no longer available.", 404)
        await notify_anonymous_user(
            partner_id,
            "Анонимный собеседник завершил разговор.",
        )
        return web.json_response({"closed": True})

    async def system_chat_messages(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        ensure_system_welcome(user_id)
        messages = get_system_messages(user_id, limit=100)
        mark_system_messages_read(user_id)
        unread_count = (
            sum(chat["unread_count"] for chat in get_matches(user_id))
            + get_system_chat_summary(user_id)["unread_count"]
            + get_support_unread_count(
                user_id,
                is_admin=user_id in admin_ids,
            )
        )
        return web.json_response(
            {
                "messages": [
                    {
                        "id": message["id"],
                        "text": message["text"],
                        "created_at": message["created_at"],
                    }
                    for message in messages
                ],
                "unread_count": unread_count,
            }
        )

    async def matches(request):
        user_id = request["telegram_id"]
        if not get_user(user_id):
            return _json_error("Create a profile in the bot first.", 404)
        return web.json_response(
            {
                "matches": [
                    {
                        **_chat_payload(match, admin_ids),
                        "matched_at": match["created_at"],
                    }
                    for match in get_matches(
                        user_id,
                        include_last_message=True,
                    )
                ]
            }
        )

    async def delete_match_endpoint(request):
        user_id = request["telegram_id"]
        try:
            partner_id = int(request.match_info["partner_id"])
        except ValueError:
            return _json_error("Invalid match.", 400)
        if partner_id == user_id:
            return _json_error("Invalid match.", 400)
        partner = get_user(partner_id)
        if not partner or not delete_match(user_id, partner_id):
            return _json_error("This match is no longer available.", 404)
        try:
            await bot.send_message(
                partner_id,
                "💔 Ваш мэтч был удалён. История переписки больше недоступна.",
            )
        except TelegramAPIError:
            logging.exception("Failed to notify user about removed Mini App match")
        return web.json_response({"deleted": True})

    async def reset_discovery(request):
        reset_views(request["telegram_id"])
        return await discover(request)

    async def undo_discovery_skip(request):
        user_id = request["telegram_id"]
        user = get_user(user_id)
        if not user:
            return _json_error("Create a profile in the bot first.", 404)
        if not user["is_active"]:
            return _json_error("Activate your profile before searching.", 403)

        profile_id = undo_last_skip(user_id)
        if not profile_id or profile_id == user_id:
            return web.json_response({"profile": None})
        profile = get_user(profile_id)
        if not profile or not profile["is_active"] or is_blocked(user_id, profile_id):
            return web.json_response({"profile": None, "unavailable": True})
        return web.json_response({"profile": _profile_payload(profile, admin_ids)})

    async def chat_messages(request):
        user_id = request["telegram_id"]
        try:
            partner_id = int(request.match_info["partner_id"])
        except ValueError:
            return _json_error("Invalid chat.", 400)
        match = get_match(user_id, partner_id)
        if not match or is_blocked(user_id, partner_id):
            return _json_error("This chat is not available.", 404)
        history = get_messages(match["id"], limit=100)
        mark_messages_read(match["id"], user_id)
        return web.json_response(
            {
                "partner": _profile_payload(get_user(partner_id), admin_ids),
                "messages": [
                    {
                        "id": item["id"],
                        "sender_id": item["sender_id"],
                        "text": item["text"],
                        "media_type": item["media_type"],
                        "media_url": (
                            f"/api/chats/{partner_id}/messages/{item['id']}/media"
                            if item["media_type"] != "text"
                            else None
                        ),
                        "created_at": item["created_at"],
                    }
                    for item in history
                ],
            }
        )

    async def send_chat_message(request):
        user_id = request["telegram_id"]
        try:
            partner_id = int(request.match_info["partner_id"])
            payload = await request.json()
            text = payload["text"].strip()
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, AttributeError):
            return _json_error("A valid chat message is required.", 400)
        if not text or len(text) > MAX_CHAT_MESSAGE_LENGTH:
            return _json_error(
                f"Message must contain 1 to {MAX_CHAT_MESSAGE_LENGTH} characters.",
                400,
            )
        match = get_match(user_id, partner_id)
        partner = get_user(partner_id)
        user = get_user(user_id)
        if not match or not partner or not user or is_blocked(user_id, partner_id):
            return _json_error("This chat is not available.", 404)
        if message_matches_banned_words(text, partner_id):
            return web.json_response({"filtered": True}, status=200)
        message_id = add_message(match["id"], user_id, partner_id, text)
        if partner["notify_messages"]:
            try:
                await bot.send_message(
                    partner_id,
                    f"💬 Сообщение от {user['name'][:100]}:\n\n{text}",
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text="💬 Ответить",
                                    callback_data=f"chat_{user_id}",
                                )
                            ]
                        ]
                    ),
                )
            except TelegramAPIError:
                logging.exception("Failed to deliver Mini App chat notification")
                return web.json_response(
                    {
                        "message_id": message_id,
                        "notification_warning": (
                            "Message saved, but Telegram could not notify the other person."
                        ),
                    },
                    status=201,
                )
        response = {"message_id": message_id}
        if not partner["notify_messages"]:
            response["notification_disabled"] = True
        return web.json_response(response, status=201)

    async def send_chat_media(request):
        user_id = request["telegram_id"]
        try:
            partner_id = int(request.match_info["partner_id"])
            form = await request.post()
            upload = form.get("file")
            caption = form.get("caption", "").strip()
        except (ValueError, TypeError, AttributeError):
            return _json_error("A valid image or audio file is required.", 400)
        if not upload or not hasattr(upload, "file"):
            return _json_error("Choose an image or audio file to send.", 400)
        if not isinstance(caption, str):
            return _json_error("Message caption must be text.", 400)
        if len(caption) > 900:
            return _json_error("A media caption can contain up to 900 characters.", 400)
        try:
            media_data = upload.file.read(MAX_CHAT_MEDIA_SIZE + 1)
        except OSError:
            logging.exception("Failed to read Mini App chat attachment")
            return _json_error("Could not read the selected file.", 400)
        if not media_data or len(media_data) > MAX_CHAT_MEDIA_SIZE:
            return _json_error("Files must be between 1 byte and 20 MB.", 400)

        media_mime_type = (upload.content_type or "").lower()
        if not re.fullmatch(r"(?:image|audio)/[a-z0-9][a-z0-9.+-]*", media_mime_type):
            return _json_error("The selected file has an invalid media type.", 400)
        if media_mime_type.startswith("image/"):
            media_type = "photo"
        elif media_mime_type.startswith("audio/"):
            media_type = "audio"
        else:
            return _json_error("Only image and audio files can be sent.", 400)

        match = get_match(user_id, partner_id)
        partner = get_user(partner_id)
        user = get_user(user_id)
        if not match or not partner or not user or is_blocked(user_id, partner_id):
            return _json_error("This chat is not available.", 404)
        if message_matches_banned_words(caption, partner_id):
            return web.json_response({"filtered": True}, status=200)

        raw_filename = upload.filename or ("photo" if media_type == "photo" else "audio")
        media_file_name = re.sub(
            r"[\x00-\x1f\x7f]",
            "",
            raw_filename.replace("\\", "/").rsplit("/", 1)[-1],
        )[:128]
        if not media_file_name:
            media_file_name = "photo" if media_type == "photo" else "audio"
        message_id = add_message(
            match["id"],
            user_id,
            partner_id,
            caption,
            media_type=media_type,
            media_data=media_data,
            media_mime_type=media_mime_type,
            media_file_name=media_file_name,
        )
        response = {"message_id": message_id}
        if partner["notify_messages"]:
            notification_caption = (
                f"{'📷 Фото' if media_type == 'photo' else '🎧 Аудио'} "
                f"от {user['name'][:100]}"
            )
            if caption:
                notification_caption += f"\n\n{caption}"
            reply_markup = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="💬 Ответить",
                            callback_data=f"chat_{user_id}",
                        )
                    ]
                ]
            )
            try:
                input_file = BufferedInputFile(media_data, filename=media_file_name)
                if media_type == "photo" and media_mime_type in {
                    "image/jpeg",
                    "image/png",
                }:
                    sent = await bot.send_photo(
                        partner_id,
                        input_file,
                        caption=notification_caption[:1024],
                        reply_markup=reply_markup,
                    )
                    stored_file_id = sent.photo[-1].file_id
                else:
                    sent = await bot.send_document(
                        partner_id,
                        input_file,
                        caption=notification_caption[:1024],
                        reply_markup=reply_markup,
                    )
                    stored_file_id = sent.document.file_id
                update_message_media_file_id(message_id, stored_file_id)
            except TelegramAPIError:
                logging.exception("Failed to deliver Mini App chat attachment")
                response["notification_warning"] = (
                    "Файл сохранён в чате, но Telegram не смог доставить его собеседнику."
                )
        else:
            response["notification_disabled"] = True
        return web.json_response(response, status=201)

    async def chat_media(request):
        user_id = request["telegram_id"]
        try:
            partner_id = int(request.match_info["partner_id"])
            message_id = int(request.match_info["message_id"])
        except ValueError:
            return _json_error("Invalid chat attachment.", 400)
        match = get_match(user_id, partner_id)
        if not match or is_blocked(user_id, partner_id):
            return _json_error("This chat is not available.", 404)
        message = get_message(match["id"], message_id)
        if not message or message["media_type"] not in {"photo", "audio"}:
            return _json_error("Attachment not found.", 404)

        if message["media_data"] is not None:
            media_data = message["media_data"]
        elif message["media_file_id"]:
            try:
                telegram_file = await bot.get_file(message["media_file_id"])
                image = BytesIO()
                await bot.download_file(telegram_file.file_path, destination=image)
                media_data = image.getvalue()
            except TelegramAPIError:
                logging.exception("Failed to retrieve chat attachment from Telegram")
                return _json_error("Could not load this attachment.", 502)
        else:
            return _json_error("Attachment is unavailable.", 404)

        content_type = message["media_mime_type"] or "application/octet-stream"
        return web.Response(
            body=media_data,
            content_type=content_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    async def _notify_like(recipient_id, sender_id):
        sender = get_user(sender_id)
        recipient = get_user(recipient_id)
        if not sender or not recipient or not recipient["notify_likes"]:
            return
        text = (
            f"❤️ Тебе поставили лайк!\n\n"
            f"👤 {sender['name'][:100]}, {sender['age']} лет\n"
            f"📍 {sender['city'][:100]}"
        )
        if sender["description"]:
            text += f"\n\n📝 {sender['description']}"
        incoming_like = next(
            (
                profile["like_message"]
                for profile in get_incoming_likes(recipient_id)
                if profile["telegram_id"] == sender_id
            ),
            "",
        )
        if incoming_like:
            text += f"\n\n💌 Сообщение для тебя: {incoming_like}"
        text += "\n\nХочешь поставить лайк в ответ?"
        try:
            await bot.send_message(
                recipient_id,
                text,
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="❤️ Лайкнуть в ответ",
                                callback_data=f"like_back_{sender_id}",
                            )
                        ]
                    ]
                ),
            )
        except TelegramForbiddenError:
            logging.info(
                "Skipped Mini App like notification for user %s: bot is blocked",
                recipient_id,
            )
        except TelegramAPIError:
            logging.exception("Failed to notify user about Mini App like")

    app.router.add_get("/", index)
    app.router.add_get("/app.js", script)
    app.router.add_get("/style.css", styles)
    app.router.add_get("/vintage-panel-frame.svg", vintage_panel_frame)
    app.router.add_get("/vintage-wave-frame.svg", vintage_wave_frame)
    app.router.add_get("/vintage-chat-row-frame.svg", vintage_chat_row_frame)
    app.router.add_get("/fonts/{filename}", font_asset)
    app.router.add_get("/badges/furry/{badge_id}", furry_badge_asset)
    app.router.add_get("/legal", legal)
    app.router.add_get("/healthz", health)
    app.router.add_get("/api/me", me)
    app.router.add_post("/api/me", create_me)
    app.router.add_get("/api/profile-tags", profile_tag_catalog)
    app.router.add_get("/api/admin/reports", admin_reports)
    app.router.add_post(
        "/api/admin/reports/{report_id}/dismiss",
        dismiss_admin_report,
    )
    app.router.add_get("/api/admin/bans", admin_bans)
    app.router.add_get("/api/admin/statistics", admin_statistics)
    app.router.add_get("/api/admin/history", admin_history)
    app.router.add_get("/api/admin/support", admin_support_requests)
    app.router.add_post("/api/support/requests", create_support_request_endpoint)
    app.router.add_get(
        "/api/support/requests/{request_id}/messages",
        support_request_messages,
    )
    app.router.add_post(
        "/api/support/requests/{request_id}/messages",
        send_support_message,
    )
    app.router.add_post(
        "/api/admin/support/{request_id}/close",
        close_admin_support_request,
    )
    app.router.add_post("/api/admin/bans/{user_id}", create_admin_ban)
    app.router.add_delete("/api/admin/bans/{user_id}", remove_admin_ban)
    app.router.add_get("/api/anonymous/status", anonymous_status)
    app.router.add_post("/api/anonymous/search", start_anonymous_search_endpoint)
    app.router.add_delete("/api/anonymous/search", cancel_anonymous_search_endpoint)
    app.router.add_get(
        "/api/anonymous/chats/{chat_id}",
        anonymous_chat_messages,
    )
    app.router.add_post(
        "/api/anonymous/chats/{chat_id}/messages",
        send_anonymous_chat_message,
    )
    app.router.add_post(
        "/api/anonymous/chats/{chat_id}/reveal",
        reveal_anonymous_chat_profile,
    )
    app.router.add_post(
        "/api/anonymous/chats/{chat_id}/close",
        close_anonymous_chat_endpoint,
    )
    app.router.add_get("/api/feed", feed)
    app.router.add_post("/api/feed/posts", create_feed_post_endpoint)
    app.router.add_get("/api/feed/posts/{post_id}/comments", feed_comments)
    app.router.add_post(
        "/api/feed/posts/{post_id}/comments",
        create_feed_comment_endpoint,
    )
    app.router.add_delete("/api/feed/posts/{post_id}", delete_feed_post_endpoint)
    app.router.add_delete(
        "/api/feed/comments/{comment_id}",
        delete_feed_comment_endpoint,
    )
    app.router.add_post("/api/location/suggest-city", suggest_city_from_location)
    app.router.add_delete("/api/location", delete_saved_location)
    app.router.add_get("/api/quiz", quiz_status)
    app.router.add_post("/api/quiz/start", quiz_start)
    app.router.add_post("/api/quiz/submit", quiz_submit)
    app.router.add_get("/api/quiz/leaderboard", quiz_leaderboard)
    app.router.add_delete("/api/quiz/result", quiz_delete_result)
    app.router.add_patch("/api/quiz/title-visibility", quiz_title_setting)
    app.router.add_patch("/api/me", update_me)
    app.router.add_patch("/api/search-settings", update_search)
    app.router.add_patch(
        "/api/profile-preferences",
        update_profile_preferences_endpoint,
    )
    app.router.add_patch("/api/account/status", update_account_status)
    app.router.add_delete("/api/account", delete_account)
    app.router.add_get("/api/discover", discover)
    app.router.add_post("/api/discover/reset", reset_discovery)
    app.router.add_post("/api/discover/undo", undo_discovery_skip)
    app.router.add_post("/api/discover/decision", discover_decision)
    app.router.add_get("/api/profiles/{profile_id}/photo", profile_photo)
    app.router.add_get("/api/profiles/{profile_id}/photos/{photo_index}", profile_photo)
    app.router.add_post("/api/profiles/{profile_id}/{action}", profile_action)
    app.router.add_get("/api/profiles/{profile_id}", public_profile)
    app.router.add_get("/api/likes", incoming_likes)
    app.router.add_post("/api/likes/respond", respond_to_like)
    app.router.add_get("/api/chats", chats)
    app.router.add_get("/api/system-chat/messages", system_chat_messages)
    app.router.add_get("/api/matches", matches)
    app.router.add_delete(
        "/api/matches/{partner_id}",
        delete_match_endpoint,
    )
    app.router.add_get("/api/chats/{partner_id}/messages", chat_messages)
    app.router.add_post("/api/chats/{partner_id}/messages", send_chat_message)
    app.router.add_post("/api/chats/{partner_id}/media", send_chat_media)
    app.router.add_get(
        "/api/chats/{partner_id}/messages/{message_id}/media",
        chat_media,
    )
    return app


async def start_miniapp_server(bot, bot_token, admin_id=None):
    app = create_miniapp_app(bot, bot_token, admin_id)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info("Telegram Mini App web server listening on port %s", port)
    return runner
