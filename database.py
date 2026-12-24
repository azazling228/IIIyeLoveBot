import os
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from furry_badges import FURRY_BADGES
from profile_tags import normalize_profile_tags

os.makedirs("/app/data", exist_ok=True)
DATABASE_NAME = "/app/data/dating.db"
SYSTEM_CHAT_WELCOME = (
    "Привет! Это служебный чат приложения «ШУЕ Знакомства» 💜\n\n"
    "Здесь появляются важные уведомления. Отправить сообщение в этот чат нельзя.\n\n"
    "В приложении можно:\n"
    "• создать или отредактировать анкету, добавить фото и выбрать до 7 интересов;\n"
    "• искать анкеты по полу и возрасту, пропускать их или ставить лайки — "
    "взаимный лайк создаёт мэтч;\n"
    "• общаться с мэтчами в личных чатах — отправлять текст, фото и голосовые сообщения;\n"
    "• искать собеседника анонимно по полу, возрасту и городу: поиск продолжится "
    "в фоне, а о совпадении придёт уведомление; каждый сам решает, открывать ли свой профиль;\n"
    "• публиковать посты и комментарии в тематической ленте, в том числе анонимно;\n"
    "• проходить тест на знание нижнего интернета, получать звания и смотреть рейтинг;\n"
    "• выбирать звериный значок для ника командой /furry;\n"
    "• выбирать оформление приложения и настраивать уведомления;\n"
    "• отправлять жалобы на анкеты и блокировать пользователей.\n\n"
    "Приятного знакомства!"
)
# ==========================================
# ПОДКЛЮЧЕНИЕ К БАЗЕ
# ==========================================

def get_connection():
    connection = sqlite3.connect(DATABASE_NAME)
    connection.row_factory = sqlite3.Row
    return connection

# ==========================================
# ИНИЦИАЛИЗАЦИЯ БАЗЫ
# ==========================================

def init_database():
    connection = get_connection()
    try:
        # ======================================
        # ПОЛЬЗОВАТЕЛИ
        # ======================================
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE NOT NULL,
                name TEXT NOT NULL,
                age INTEGER NOT NULL,
                gender TEXT NOT NULL,
                city TEXT NOT NULL,
                search_gender TEXT NOT NULL,
                search_age_min INTEGER NOT NULL,
                search_age_max INTEGER NOT NULL,
                photo_file_id TEXT,
                photo_file_ids TEXT NOT NULL DEFAULT '[]',
                description TEXT,
                total_likes_received INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                notify_likes INTEGER NOT NULL DEFAULT 1,
                notify_matches INTEGER NOT NULL DEFAULT 1,
                notify_messages INTEGER NOT NULL DEFAULT 1,
                banned_words TEXT NOT NULL DEFAULT '',
                quiz_attempts_remaining INTEGER NOT NULL DEFAULT 2,
                quiz_last_refill_month TEXT NOT NULL DEFAULT '',
                quiz_show_title INTEGER NOT NULL DEFAULT 1,
                profile_tags TEXT NOT NULL DEFAULT '[]',
                furry_badge TEXT
            )
        """)

        # --------------------------------------
        # МИГРАЦИЯ СТАРОЙ БАЗЫ
        # --------------------------------------
        columns = connection.execute(
            "PRAGMA table_info(users)"
        ).fetchall()
        column_names = {column["name"] for column in columns}
        if "photo_file_id" not in column_names:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN photo_file_id TEXT
            """)
        if "photo_file_ids" not in column_names:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN photo_file_ids TEXT NOT NULL DEFAULT '[]'
            """)
        if "description" not in column_names:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN description TEXT
            """)
        migrate_total_likes = "total_likes_received" not in column_names
        if migrate_total_likes:
            connection.execute("""
                ALTER TABLE users
                ADD COLUMN total_likes_received INTEGER NOT NULL DEFAULT 0
            """)
        for column_name, column_definition in (
            ("is_active", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_likes", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_matches", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_messages", "INTEGER NOT NULL DEFAULT 1"),
            ("banned_words", "TEXT NOT NULL DEFAULT ''"),
            ("quiz_attempts_remaining", "INTEGER NOT NULL DEFAULT 2"),
            ("quiz_last_refill_month", "TEXT NOT NULL DEFAULT ''"),
            ("quiz_show_title", "INTEGER NOT NULL DEFAULT 1"),
            ("profile_tags", "TEXT NOT NULL DEFAULT '[]'"),
            ("furry_badge", "TEXT"),
        ):
            if column_name not in column_names:
                connection.execute(
                    f"ALTER TABLE users ADD COLUMN {column_name} {column_definition}"
                )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS bot_statistics_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL CHECK (
                    event_type IN (
                        'new_user',
                        'profile_created',
                        'profile_deleted',
                        'match_created',
                        'report_received'
                    )
                ),
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_bot_statistics_events_created
            ON bot_statistics_events(created_at, event_type)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS bot_statistics_seen_users (
                telegram_id INTEGER PRIMARY KEY
            )
        """)
        connection.execute("""
            INSERT OR IGNORE INTO bot_statistics_seen_users (telegram_id)
            SELECT telegram_id FROM users
        """)
        if "last_active_at" not in column_names:
            connection.execute(
                "ALTER TABLE users ADD COLUMN last_active_at TEXT"
            )
            connection.execute(
                "UPDATE users SET last_active_at = datetime('now') "
                "WHERE last_active_at IS NULL"
            )

        # ======================================
        # ПРОСМОТРЫ
        # ======================================
        connection.execute("""
            CREATE TABLE IF NOT EXISTS views (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                viewer_id INTEGER NOT NULL,
                viewed_id INTEGER NOT NULL,
                UNIQUE(viewer_id, viewed_id)
            )
        """)

        # ======================================
        # ЛАЙКИ
        # ======================================
        connection.execute("""
            CREATE TABLE IF NOT EXISTS likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_user INTEGER NOT NULL,
                to_user INTEGER NOT NULL,
                message TEXT NOT NULL DEFAULT '',
                UNIQUE(from_user, to_user)
            )
        """)
        like_columns = connection.execute(
            "PRAGMA table_info(likes)"
        ).fetchall()
        if "message" not in {column["name"] for column in like_columns}:
            connection.execute("""
                ALTER TABLE likes
                ADD COLUMN message TEXT NOT NULL DEFAULT ''
            """)
        if migrate_total_likes:
            connection.execute("""
                UPDATE users
                SET total_likes_received = (
                    SELECT COUNT(*)
                    FROM likes
                    WHERE likes.to_user = users.telegram_id
                )
            """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS quiz_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                score INTEGER NOT NULL,
                total_questions INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_quiz_results_user
            ON quiz_results(user_id, score DESC)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS quiz_sessions (
                session_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                questions_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ======================================
        # МЭТЧИ
        # ======================================
        connection.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_one INTEGER NOT NULL,
                user_two INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_one, user_two)
            )
        """)

        # ======================================
        # СООБЩЕНИЯ
        # ======================================
        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                media_type TEXT NOT NULL DEFAULT 'text',
                media_file_id TEXT,
                media_data BLOB,
                media_mime_type TEXT,
                media_file_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read_at TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS system_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_id INTEGER NOT NULL,
                notification_key TEXT,
                text TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read_at TIMESTAMP,
                UNIQUE(recipient_id, notification_key)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS support_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'closed')),
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP,
                closed_by INTEGER
            )
        """)
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_support_requests_open_user
            ON support_requests(user_id)
            WHERE status = 'open'
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                read_at TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_support_messages_request
            ON support_messages(request_id, id)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS anonymous_search_queue (
                user_id INTEGER PRIMARY KEY,
                target_gender TEXT NOT NULL,
                target_age INTEGER,
                target_city TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS anonymous_chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS anonymous_chat_participants (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                profile_revealed INTEGER NOT NULL DEFAULT 0
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_anonymous_chat_participants_chat
            ON anonymous_chat_participants(chat_id)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS anonymous_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read_at TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_anonymous_messages_chat
            ON anonymous_messages(chat_id, id)
        """)

        message_columns = connection.execute(
            "PRAGMA table_info(messages)"
        ).fetchall()
        message_column_names = {column["name"] for column in message_columns}
        if "read_at" not in message_column_names:
            connection.execute("""
                ALTER TABLE messages
                ADD COLUMN read_at TIMESTAMP
            """)
        for column_name, column_definition in (
            ("media_type", "TEXT NOT NULL DEFAULT 'text'"),
            ("media_file_id", "TEXT"),
            ("media_data", "BLOB"),
            ("media_mime_type", "TEXT"),
            ("media_file_name", "TEXT"),
        ):
            if column_name not in message_column_names:
                connection.execute(
                    f"ALTER TABLE messages ADD COLUMN {column_name} {column_definition}"
                )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS skips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                viewer_id INTEGER NOT NULL,
                skipped_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS blocks (
                blocker_id INTEGER NOT NULL,
                blocked_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (blocker_id, blocked_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_id INTEGER NOT NULL,
                reported_id INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notified INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(reporter_id, reported_id)
            )
        """)
        report_columns = connection.execute(
            "PRAGMA table_info(reports)"
        ).fetchall()
        if "notified" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN notified INTEGER NOT NULL DEFAULT 0
            """)
        if "reason" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN reason TEXT NOT NULL DEFAULT ''
            """)
        if "status" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'
            """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS feed_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                author_id INTEGER NOT NULL,
                board TEXT NOT NULL CHECK (board IN ('boys', 'girls', 'all', 'shue')),
                is_anonymous INTEGER NOT NULL DEFAULT 0 CHECK (is_anonymous IN (0, 1)),
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS feed_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL,
                author_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                is_anonymous INTEGER NOT NULL DEFAULT 0 CHECK (is_anonymous IN (0, 1)),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        feed_comment_columns = connection.execute(
            "PRAGMA table_info(feed_comments)"
        ).fetchall()
        if "is_anonymous" not in {
            column["name"] for column in feed_comment_columns
        }:
            connection.execute("""
                ALTER TABLE feed_comments
                ADD COLUMN is_anonymous INTEGER NOT NULL DEFAULT 0
                CHECK (is_anonymous IN (0, 1))
            """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS blocks (
                blocker_id INTEGER NOT NULL,
                blocked_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (blocker_id, blocked_id)
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_id INTEGER NOT NULL,
                reported_id INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notified INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(reporter_id, reported_id)
            )
        """)
        report_columns = connection.execute(
            "PRAGMA table_info(reports)"
        ).fetchall()
        if "notified" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN notified INTEGER NOT NULL DEFAULT 0
            """)
        if "reason" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN reason TEXT NOT NULL DEFAULT ''
            """)
        if "status" not in {column["name"] for column in report_columns}:
            connection.execute("""
                ALTER TABLE reports
                ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'
            """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS user_bans (
                telegram_id INTEGER PRIMARY KEY,
                banned_by INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                expires_at TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS admin_action_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT NOT NULL CHECK (
                    action_type IN (
                        'ban',
                        'unban',
                        'dismiss_report',
                        'delete_post',
                        'delete_comment',
                        'close_support_request'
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
        history_schema = connection.execute(
            """
            SELECT sql
            FROM sqlite_master
            WHERE type = 'table' AND name = 'admin_action_history'
            """
        ).fetchone()["sql"]
        if "'close_support_request'" not in history_schema:
            connection.execute(
                "ALTER TABLE admin_action_history RENAME TO admin_action_history_old"
            )
            connection.execute("""
                CREATE TABLE admin_action_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_type TEXT NOT NULL CHECK (
                        action_type IN (
                            'ban',
                            'unban',
                            'dismiss_report',
                            'delete_post',
                            'delete_comment',
                            'close_support_request'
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
            connection.execute("""
                INSERT INTO admin_action_history
                SELECT * FROM admin_action_history_old
            """)
            connection.execute("DROP TABLE admin_action_history_old")
        feed_post_columns = connection.execute(
            "PRAGMA table_info(feed_posts)"
        ).fetchall()
        if "board" not in {column["name"] for column in feed_post_columns}:
            connection.execute("""
                ALTER TABLE feed_posts
                ADD COLUMN board TEXT NOT NULL DEFAULT 'all'
                CHECK (board IN ('boys', 'girls', 'all', 'shue'))
            """)
        if "is_anonymous" not in {column["name"] for column in feed_post_columns}:
            connection.execute("""
                ALTER TABLE feed_posts
                ADD COLUMN is_anonymous INTEGER NOT NULL DEFAULT 0
                CHECK (is_anonymous IN (0, 1))
            """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS feed_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_id INTEGER NOT NULL,
                post_id INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(reporter_id, post_id)
            )
        """)

        # ======================================
        # ИНДЕКСЫ
        # ======================================
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_telegram_id
            ON users(telegram_id)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_search
            ON users(city, gender, age)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_views_viewer
            ON views(viewer_id, viewed_id)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_likes_from
            ON likes(from_user, to_user)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_likes_to
            ON likes(to_user, from_user)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_matches_user_one
            ON matches(user_one)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_matches_user_two
            ON matches(user_two)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_match
            ON messages(match_id, created_at)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_receiver
            ON messages(receiver_id, created_at)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_unread
            ON messages(receiver_id, read_at, match_id)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_system_messages_unread
            ON system_messages(recipient_id, read_at, id)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_skips_viewer
            ON skips(viewer_id, id)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_feed_posts_board_created
            ON feed_posts(board, created_at DESC)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_feed_comments_post_created
            ON feed_comments(post_id, created_at, id)
        """)
        connection.execute(
            """
            INSERT OR IGNORE INTO system_messages (
                recipient_id, notification_key, text
            )
            SELECT telegram_id, 'welcome', ?
            FROM users
            """,
            (SYSTEM_CHAT_WELCOME,),
        )
        connection.execute(
            """
            UPDATE system_messages
            SET text = ?
            WHERE notification_key = 'welcome' AND text != ?
            """,
            (SYSTEM_CHAT_WELCOME, SYSTEM_CHAT_WELCOME),
        )

        connection.commit()
    finally:
        connection.close()


def _record_admin_action(
    connection,
    action_type,
    actor_id,
    target_id,
    reason="",
    duration_seconds=None,
    expires_at=None,
    report_id=None,
    reporter_id=None,
    report_reason="",
    item_id=None,
):
    def user_name(user_id):
        user = connection.execute(
            "SELECT name FROM users WHERE telegram_id = ?",
            (user_id,),
        ).fetchone()
        return user["name"] if user else f"Пользователь #{user_id}"

    reporter_name = user_name(reporter_id) if reporter_id is not None else None
    connection.execute(
        """
        INSERT INTO admin_action_history (
            action_type,
            actor_id,
            actor_name,
            target_id,
            target_name,
            reason,
            duration_seconds,
            expires_at,
            report_id,
            reporter_id,
            reporter_name,
            report_reason,
            item_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            action_type,
            actor_id,
            user_name(actor_id),
            target_id,
            user_name(target_id),
            reason or "",
            duration_seconds,
            expires_at,
            report_id,
            reporter_id,
            reporter_name,
            report_reason or "",
            item_id,
        ),
    )


# ==========================================
# ПОЛУЧИТЬ ПОЛЬЗОВАТЕЛЯ
# ==========================================

def get_user(telegram_id):
    connection = get_connection()
    try:
        user = connection.execute(
            """
            SELECT *
            FROM users
            WHERE telegram_id = ?
            """,
            (telegram_id,)
        ).fetchone()
        return user
    finally:
        connection.close()


def record_bot_user_seen(telegram_id):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO bot_statistics_seen_users (telegram_id)
            VALUES (?)
            """,
            (telegram_id,),
        )
        if cursor.rowcount:
            connection.execute(
                """
                INSERT INTO bot_statistics_events (event_type)
                VALUES ('new_user')
                """
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def get_bot_statistics(start_date, end_date):
    connection = get_connection()
    try:
        totals = connection.execute(
            """
            SELECT
                COALESCE(SUM(event_type = 'new_user'), 0) AS new_users,
                COALESCE(SUM(event_type = 'profile_created'), 0) AS profiles_created,
                COALESCE(SUM(event_type = 'profile_deleted'), 0) AS profiles_deleted,
                COALESCE(SUM(event_type = 'match_created'), 0) AS matches_created,
                COALESCE(SUM(event_type = 'report_received'), 0) AS reports_received
            FROM bot_statistics_events
            WHERE date(created_at) BETWEEN ? AND ?
            """,
            (start_date, end_date),
        ).fetchone()
        current_profiles = connection.execute(
            "SELECT COUNT(*) AS count FROM users"
        ).fetchone()["count"]

        period_days = (
            datetime.strptime(end_date, "%Y-%m-%d").date()
            - datetime.strptime(start_date, "%Y-%m-%d").date()
        ).days
        if period_days <= 62:
            bucket_unit = "day"
            bucket_modifier = "+1 day"
            bucket_expression = "date(event.created_at)"
            bucket_start = start_date
            bucket_end = end_date
        elif period_days <= 730:
            bucket_unit = "week"
            bucket_modifier = "+7 days"
            bucket_expression = "date(event.created_at, 'weekday 0', '-6 days')"
            start_day = datetime.strptime(start_date, "%Y-%m-%d").date()
            end_day = datetime.strptime(end_date, "%Y-%m-%d").date()
            bucket_start = (start_day - timedelta(days=start_day.weekday())).isoformat()
            bucket_end = (end_day - timedelta(days=end_day.weekday())).isoformat()
        else:
            bucket_unit = "month"
            bucket_modifier = "+1 month"
            bucket_expression = "date(event.created_at, 'start of month')"
            bucket_start = start_date[:7] + "-01"
            bucket_end = end_date[:7] + "-01"

        series = connection.execute(
            f"""
            WITH RECURSIVE buckets(bucket) AS (
                SELECT date(?)
                UNION ALL
                SELECT date(bucket, ?)
                FROM buckets
                WHERE bucket < date(?)
            ),
            daily_events AS (
                SELECT
                    {bucket_expression} AS bucket,
                    SUM(event.event_type = 'new_user') AS new_users,
                    SUM(event.event_type = 'profile_created') AS profiles_created,
                    SUM(event.event_type = 'profile_deleted') AS profiles_deleted
                FROM bot_statistics_events AS event
                WHERE date(event.created_at) BETWEEN ? AND ?
                GROUP BY bucket
            )
            SELECT
                buckets.bucket AS date,
                COALESCE(daily_events.new_users, 0) AS new_users,
                COALESCE(daily_events.profiles_created, 0) AS profiles_created,
                COALESCE(daily_events.profiles_deleted, 0) AS profiles_deleted
            FROM buckets
            LEFT JOIN daily_events ON daily_events.bucket = buckets.bucket
            ORDER BY buckets.bucket
            """,
            (
                bucket_start,
                bucket_modifier,
                bucket_end,
                start_date,
                end_date,
            ),
        ).fetchall()
        return {
            "totals": dict(totals),
            "current_profiles": current_profiles,
            "bucket": bucket_unit,
            "series": [dict(row) for row in series],
        }
    finally:
        connection.close()


def update_furry_badge(telegram_id, badge_id):
    if badge_id not in FURRY_BADGES:
        raise ValueError(f"Unknown furry badge: {badge_id}")
    connection = get_connection()
    try:
        cursor = connection.execute(
            "UPDATE users SET furry_badge = ? WHERE telegram_id = ?",
            (badge_id, telegram_id),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def touch_user_activity(telegram_id):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            UPDATE users
            SET last_active_at = datetime('now')
            WHERE telegram_id = ?
            """,
            (telegram_id,),
        )
        connection.execute(
            """
            DELETE FROM system_messages
            WHERE recipient_id = ?
              AND notification_key LIKE 'reengagement-%'
            """,
            (telegram_id,),
        )
        connection.commit()
    finally:
        connection.close()


def get_reengagement_candidates():
    connection = get_connection()
    try:
        users = connection.execute(
            """
            SELECT telegram_id, name,
                   CAST(julianday('now') - julianday(last_active_at) AS INTEGER)
                       AS inactive_days
            FROM users
            WHERE is_active = 1
            """
        ).fetchall()
        candidates = []
        for user in users:
            inactive_days = user["inactive_days"]
            if inactive_days >= 30:
                stage = "30"
            elif inactive_days >= 14:
                stage = "14"
            elif inactive_days >= 7:
                stage = "7"
            else:
                continue
            notification_key = f"reengagement-{stage}"
            sent = connection.execute(
                """
                SELECT 1
                FROM system_messages
                WHERE recipient_id = ? AND notification_key = ?
                """,
                (user["telegram_id"], notification_key),
            ).fetchone()
            if not sent:
                candidates.append({
                    "telegram_id": user["telegram_id"],
                    "name": user["name"],
                    "inactive_days": inactive_days,
                    "stage": stage,
                    "notification_key": notification_key,
                })
        return candidates
    finally:
        connection.close()


def expire_timed_user_bans():
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        bans = connection.execute(
            """
            SELECT telegram_id, expires_at
            FROM user_bans
            WHERE expires_at IS NOT NULL
              AND datetime(expires_at) <= CURRENT_TIMESTAMP
            """
        ).fetchall()
        expired = []
        for ban in bans:
            telegram_id = ban["telegram_id"]
            notification_key = f"ban-expired-{telegram_id}"
            exists = connection.execute(
                """
                SELECT 1
                FROM system_messages
                WHERE recipient_id = ? AND notification_key = ?
                """,
                (telegram_id, notification_key),
            ).fetchone()
            connection.execute(
                "DELETE FROM user_bans WHERE telegram_id = ?",
                (telegram_id,),
            )
            if not exists:
                expired.append({
                    "telegram_id": telegram_id,
                    "expires_at": ban["expires_at"],
                    "notification_key": notification_key,
                })
        connection.commit()
        return expired
    finally:
        connection.close()


def get_user_ban(telegram_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT telegram_id, banned_by, reason, expires_at, created_at
            FROM user_bans
            WHERE telegram_id = ?
              AND (expires_at IS NULL OR datetime(expires_at) > CURRENT_TIMESTAMP)
            """,
            (telegram_id,),
        ).fetchone()
    finally:
        connection.close()


def create_user_ban(
    telegram_id,
    banned_by,
    reason="",
    duration_seconds=None,
    report_id=None,
    report_notification=None,
):
    expires_at = None
    if duration_seconds is not None:
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)
        ).strftime("%Y-%m-%d %H:%M:%S")

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        report = None
        if report_id is not None:
            if not isinstance(report_notification, str) or not report_notification:
                raise ValueError("A report notification is required.")
            report = connection.execute(
                """
                SELECT reporter_id, reason
                FROM reports
                WHERE id = ? AND reported_id = ? AND status = 'pending'
                """,
                (report_id, telegram_id),
            ).fetchone()
            if not report:
                connection.rollback()
                return None

        connection.execute(
            """
            INSERT INTO user_bans (telegram_id, banned_by, reason, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                banned_by = excluded.banned_by,
                reason = excluded.reason,
                expires_at = excluded.expires_at,
                created_at = CURRENT_TIMESTAMP
            """,
            (telegram_id, banned_by, reason, expires_at),
        )
        if report is not None:
            connection.execute(
                """
                UPDATE reports
                SET status = 'blocked'
                WHERE id = ? AND status = 'pending'
                """,
                (report_id,),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO system_messages (
                    recipient_id, notification_key, text
                )
                VALUES (?, ?, ?)
                """,
                (
                    report["reporter_id"],
                    f"report-{report_id}-blocked",
                    report_notification,
                ),
            )
        _record_admin_action(
            connection,
            "ban",
            banned_by,
            telegram_id,
            reason=reason,
            duration_seconds=duration_seconds,
            expires_at=expires_at,
            report_id=report_id,
            reporter_id=report["reporter_id"] if report else None,
            report_reason=report["reason"] if report else "",
        )
        connection.commit()
        return get_user_ban(telegram_id)
    finally:
        connection.close()


def get_active_user_bans():
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                user_bans.telegram_id,
                users.name AS user_name,
                user_bans.banned_by,
                user_bans.reason,
                user_bans.expires_at,
                user_bans.created_at
            FROM user_bans
            LEFT JOIN users ON users.telegram_id = user_bans.telegram_id
            WHERE user_bans.expires_at IS NULL
               OR datetime(user_bans.expires_at) > CURRENT_TIMESTAMP
            ORDER BY user_bans.created_at DESC, user_bans.telegram_id
            """
        ).fetchall()
    finally:
        connection.close()


def remove_user_ban(telegram_id, removed_by=None):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        ban = connection.execute(
            """
            SELECT reason, expires_at
            FROM user_bans
            WHERE telegram_id = ?
            """,
            (telegram_id,),
        ).fetchone()
        if not ban:
            connection.rollback()
            return False
        cursor = connection.execute(
            "DELETE FROM user_bans WHERE telegram_id = ?",
            (telegram_id,),
        )
        if cursor.rowcount and removed_by is not None:
            _record_admin_action(
                connection,
                "unban",
                removed_by,
                telegram_id,
                reason=ban["reason"],
                expires_at=ban["expires_at"],
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def get_admin_action_history(limit=50, before_id=None):
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("History limit must be between 1 and 100.")
    if before_id is not None and (
        not isinstance(before_id, int) or before_id <= 0
    ):
        raise ValueError("History cursor must be a positive integer.")

    connection = get_connection()
    try:
        if before_id is None:
            rows = connection.execute(
                """
                SELECT *
                FROM admin_action_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT *
                FROM admin_action_history
                WHERE id < ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (before_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


# ==========================================
# СОЗДАТЬ ПОЛЬЗОВАТЕЛЯ
# ==========================================

def create_user(
    telegram_id,
    name,
    age,
    gender,
    city,
    search_gender,
    search_age_min,
    search_age_max,
    photo_file_id,
    description="",
    photo_file_ids=None,
    profile_tags=None,
):
    profile_tags_json = json.dumps(
        normalize_profile_tags(profile_tags or []),
        ensure_ascii=False,
    )
    connection = get_connection()
    try:
        connection.execute(
            """
            INSERT INTO users (
                telegram_id,
                name,
                age,
                gender,
                city,
                search_gender,
                search_age_min,
                search_age_max,
                photo_file_id,
                photo_file_ids,
                description,
                profile_tags
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                telegram_id,
                name,
                age,
                gender,
                city,
                search_gender,
                search_age_min,
                search_age_max,
                photo_file_id,
                json.dumps(
                    photo_file_ids
                    if photo_file_ids is not None
                    else ([photo_file_id] if photo_file_id else []),
                    ensure_ascii=False,
                ),
                description,
                profile_tags_json,
            )
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO system_messages (
                recipient_id, notification_key, text
            )
            VALUES (?, 'welcome', ?)
            """,
            (telegram_id, SYSTEM_CHAT_WELCOME),
        )
        connection.execute(
            """
            INSERT INTO bot_statistics_events (event_type)
            VALUES ('profile_created')
            """
        )
        connection.commit()
    finally:
        connection.close()

# ==========================================
# ОБНОВИТЬ НАСТРОЙКИ ПОИСКА
# ==========================================

def update_search_settings(
    telegram_id,
    search_gender,
    search_age_min,
    search_age_max
):
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE users
            SET
                search_gender = ?,
                search_age_min = ?,
                search_age_max = ?
            WHERE telegram_id = ?
            """,
            (
                search_gender,
                search_age_min,
                search_age_max,
                telegram_id,
            )
        )
        connection.commit()
    finally:
        connection.close()

def update_profile_preferences(
    telegram_id,
    notify_likes,
    notify_matches,
    notify_messages,
    banned_words,
):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            UPDATE users
            SET notify_likes = ?,
                notify_matches = ?,
                notify_messages = ?,
                banned_words = ?
            WHERE telegram_id = ?
            """,
            (
                int(notify_likes),
                int(notify_matches),
                int(notify_messages),
                banned_words,
                telegram_id,
            ),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

def update_profile_active(telegram_id, is_active):
    connection = get_connection()
    try:
        cursor = connection.execute(
            "UPDATE users SET is_active = ? WHERE telegram_id = ?",
            (int(is_active), telegram_id),
        )
        if not is_active:
            connection.execute(
                "DELETE FROM anonymous_search_queue WHERE user_id = ?",
                (telegram_id,),
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

def message_matches_banned_words(text, recipient_id):
    import re

    recipient = get_user(recipient_id)
    if not recipient or not recipient["banned_words"]:
        return False
    normalized_text = text.casefold()
    for entry in recipient["banned_words"].splitlines():
        phrase = " ".join(entry.casefold().split())
        if not phrase:
            continue
        if " " in phrase:
            if phrase in " ".join(normalized_text.split()):
                return True
        elif re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized_text):
            return True
    return False

def update_profile_city(telegram_id, city):
    connection = get_connection()
    try:
        connection.execute(
            "UPDATE users SET city = ? WHERE telegram_id = ?",
            (city, telegram_id),
        )
        connection.commit()
    finally:
        connection.close()

def update_profile_fields(telegram_id, name, city, description, profile_tags=None):
    profile_tags_json = (
        json.dumps(normalize_profile_tags(profile_tags), ensure_ascii=False)
        if profile_tags is not None
        else None
    )
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            UPDATE users
            SET name = ?, city = ?, description = ?,
                profile_tags = COALESCE(?, profile_tags)
            WHERE telegram_id = ?
            """,
            (name, city, description, profile_tags_json, telegram_id),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

def update_profile_photo(telegram_id, photo_file_id):
    connection = get_connection()
    try:
        connection.execute(
            "UPDATE users SET photo_file_id = ? WHERE telegram_id = ?",
            (photo_file_id, telegram_id),
        )
        connection.commit()
    finally:
        connection.close()


def update_profile_photos(telegram_id, photo_file_ids):
    photo_file_ids = list(photo_file_ids)
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            UPDATE users
            SET photo_file_id = ?, photo_file_ids = ?
            WHERE telegram_id = ?
            """,
            (
                photo_file_ids[0] if photo_file_ids else None,
                json.dumps(photo_file_ids, ensure_ascii=False),
                telegram_id,
            ),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def get_profile_photo_ids(user):
    raw_photo_ids = user["photo_file_ids"] if "photo_file_ids" in user.keys() else ""
    try:
        photo_ids = json.loads(raw_photo_ids or "[]")
    except (TypeError, json.JSONDecodeError):
        photo_ids = []
    photo_ids = [photo_id for photo_id in photo_ids if isinstance(photo_id, str) and photo_id]
    if not photo_ids and user["photo_file_id"]:
        photo_ids = [user["photo_file_id"]]
    return photo_ids[:3]

# ==========================================
# ПОИСК АНКЕТ
# ==========================================

def find_profiles(
    telegram_id,
    city,
    search_gender,
    age_min,
    age_max
):
    connection = get_connection()
    try:
        if search_gender == "all":
            users = connection.execute(
                """
                SELECT *
                FROM users
                WHERE telegram_id != ?
                  AND is_active = 1
                  AND age BETWEEN ? AND ?
                  AND NOT EXISTS (
                      SELECT 1 FROM blocks
                      WHERE (blocker_id = ? AND blocked_id = users.telegram_id)
                         OR (blocker_id = users.telegram_id AND blocked_id = ?)
                  )
                ORDER BY
                    CASE
                        WHEN city = ? THEN 0
                        ELSE 1
                    END,
                    RANDOM()
                """,
                (
                    telegram_id,
                    age_min,
                    age_max,
                    telegram_id,
                    telegram_id,
                    city,
                )
            ).fetchall()
        else:
            users = connection.execute(
                """
                SELECT *
                FROM users
                WHERE telegram_id != ?
                  AND is_active = 1
                  AND gender = ?
                  AND age BETWEEN ? AND ?
                  AND NOT EXISTS (
                      SELECT 1 FROM blocks
                      WHERE (blocker_id = ? AND blocked_id = users.telegram_id)
                         OR (blocker_id = users.telegram_id AND blocked_id = ?)
                  )
                ORDER BY
                    CASE
                        WHEN city = ? THEN 0
                        ELSE 1
                    END,
                    RANDOM()
                """,
                (
                    telegram_id,
                    search_gender,
                    age_min,
                    age_max,
                    telegram_id,
                    telegram_id,
                    city,
                )
            ).fetchall()
        return users
    finally:
        connection.close()

# ==========================================
# ПОЛУЧИТЬ СЛЕДУЮЩУЮ АНКЕТУ
# ==========================================

def get_next_profile(telegram_id, city, search_gender, age_min, age_max):
    connection = get_connection()
    try:
        current_user = connection.execute(
            "SELECT is_active FROM users WHERE telegram_id = ?",
            (telegram_id,),
        ).fetchone()
        if not current_user or not current_user["is_active"]:
            return None
        if search_gender == "all":
            user = connection.execute(
                """
                SELECT *
                FROM users
                WHERE telegram_id != ?
                  AND is_active = 1
                  AND age BETWEEN ? AND ?
                  AND NOT EXISTS (
                      SELECT 1 FROM blocks
                      WHERE (blocker_id = ? AND blocked_id = users.telegram_id)
                         OR (blocker_id = users.telegram_id AND blocked_id = ?)
                  )
                  AND telegram_id NOT IN (
                      SELECT viewed_id
                      FROM views
                      WHERE viewer_id = ?
                  )
                ORDER BY
                    CASE WHEN city = ? THEN 0 ELSE 1 END,
                    RANDOM()
                LIMIT 1
                """,
                (
                    telegram_id,
                    age_min,
                    age_max,
                    telegram_id,
                    telegram_id,
                    telegram_id,
                    city,
                ),
            ).fetchone()
        else:
            user = connection.execute(
                """
                SELECT *
                FROM users
                WHERE telegram_id != ?
                  AND is_active = 1
                  AND gender = ?
                  AND age BETWEEN ? AND ?
                  AND NOT EXISTS (
                      SELECT 1 FROM blocks
                      WHERE (blocker_id = ? AND blocked_id = users.telegram_id)
                         OR (blocker_id = users.telegram_id AND blocked_id = ?)
                  )
                  AND telegram_id NOT IN (
                      SELECT viewed_id
                      FROM views
                      WHERE viewer_id = ?
                  )
                ORDER BY
                    CASE WHEN city = ? THEN 0 ELSE 1 END,
                    RANDOM()
                LIMIT 1
                """,
                (
                    telegram_id,
                    search_gender,
                    age_min,
                    age_max,
                    telegram_id,
                    telegram_id,
                    telegram_id,
                    city,
                ),
            ).fetchone()

        return user

    finally:
        connection.close()

# ==========================================
# ДОБАВИТЬ ПРОСМОТР
# ==========================================

def add_view(
    viewer_id,
    viewed_id
):
    if viewer_id == viewed_id:
        return
    connection = get_connection()
    try:
        connection.execute(
            """
            INSERT OR IGNORE INTO views (
                viewer_id,
                viewed_id
            )
            VALUES (?, ?)
            """,
            (
                viewer_id,
                viewed_id,
            )
        )
        connection.commit()
    finally:
        connection.close()

def has_viewed(viewer_id, viewed_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT 1
            FROM views
            WHERE viewer_id = ? AND viewed_id = ?
            LIMIT 1
            """,
            (viewer_id, viewed_id),
        ).fetchone() is not None
    finally:
        connection.close()

def add_skip(viewer_id, skipped_id):
    connection = get_connection()
    try:
        connection.execute(
            "DELETE FROM skips WHERE viewer_id = ? AND skipped_id = ?",
            (viewer_id, skipped_id),
        )
        connection.execute(
            "INSERT INTO skips (viewer_id, skipped_id) VALUES (?, ?)",
            (viewer_id, skipped_id),
        )
        connection.commit()
    finally:
        connection.close()

def undo_last_skip(viewer_id):
    connection = get_connection()
    try:
        skip = connection.execute(
            """
            SELECT id, skipped_id
            FROM skips
            WHERE viewer_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (viewer_id,),
        ).fetchone()
        if not skip:
            return None
        connection.execute("DELETE FROM skips WHERE id = ?", (skip["id"],))
        connection.commit()
        return skip["skipped_id"]
    finally:
        connection.close()

def reset_views(viewer_id):
    connection = get_connection()
    try:
        cursor = connection.execute(
            "DELETE FROM views WHERE viewer_id = ?",
            (viewer_id,),
        )
        connection.execute(
            "DELETE FROM skips WHERE viewer_id = ?",
            (viewer_id,),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()

# ==========================================
# ДОБАВИТЬ ЛАЙК
# ==========================================

def add_like(
    from_user,
    to_user,
    message="",
):
    if from_user == to_user:
        return
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO likes (
                from_user,
                to_user,
                message
            )
            VALUES (?, ?, ?)
            """,
            (
                from_user,
                to_user,
                message,
            )
        )
        if cursor.rowcount > 0:
            connection.execute(
                """
                UPDATE users
                SET total_likes_received = total_likes_received + 1
                WHERE telegram_id = ?
                """,
                (to_user,),
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

def remove_like(from_user, to_user):
    connection = get_connection()
    try:
        connection.execute(
            "DELETE FROM likes WHERE from_user = ? AND to_user = ?",
            (from_user, to_user),
        )
        connection.commit()
    finally:
        connection.close()

def get_incoming_likes(telegram_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT users.*, likes.message AS like_message
            FROM likes
            JOIN users ON users.telegram_id = likes.from_user
            WHERE likes.to_user = ?
              AND NOT EXISTS (
                  SELECT 1 FROM likes AS reciprocal
                  WHERE reciprocal.from_user = ? AND reciprocal.to_user = likes.from_user
              )
            ORDER BY likes.rowid DESC
            """,
            (telegram_id, telegram_id),
        ).fetchall()
    finally:
        connection.close()

# ==========================================
# ПРОВЕРИТЬ ЛАЙК
# ==========================================

def has_like(
    from_user,
    to_user
):
    connection = get_connection()
    try:
        like = connection.execute(
            """
            SELECT 1
            FROM likes
            WHERE from_user = ?
              AND to_user = ?
            LIMIT 1
            """,
            (
                from_user,
                to_user,
            )
        ).fetchone()
        return like is not None
    finally:
        connection.close()

# ==========================================
# ПРОВЕРИТЬ ВЗАИМНЫЙ ЛАЙК
# ==========================================

def is_mutual_like(
    user_id,
    other_user_id
):
    return (
        has_like(user_id, other_user_id)
        and has_like(other_user_id, user_id)
    )

# ==========================================
# СОЗДАТЬ МЭТЧ
# ==========================================

def create_match(
    user_one,
    user_two
):
    if user_one == user_two:
        return False
    if user_one > user_two:
        user_one, user_two = user_two, user_one
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO matches (
                user_one,
                user_two
            )
            VALUES (?, ?)
            """,
            (
                user_one,
                user_two,
            )
        )
        if cursor.rowcount:
            connection.execute(
                """
                INSERT INTO bot_statistics_events (event_type)
                VALUES ('match_created')
                """
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

# ==========================================
# ПОЛУЧИТЬ ВСЕ МЭТЧИ ПОЛЬЗОВАТЕЛЯ
# ==========================================

def get_matches(
    telegram_id,
    include_last_message=False,
):
    connection = get_connection()
    try:
        last_message_fields = ""
        order_by = "matches.created_at DESC"
        if include_last_message:
            last_message_fields = """
                ,
                (
                    SELECT messages.text
                    FROM messages
                    WHERE messages.match_id = matches.id
                    ORDER BY messages.id DESC
                    LIMIT 1
                ) AS last_message,
                (
                    SELECT messages.created_at
                    FROM messages
                    WHERE messages.match_id = matches.id
                    ORDER BY messages.id DESC
                    LIMIT 1
                ) AS last_message_at
            """
            order_by = "COALESCE(last_message_at, matches.created_at) DESC"
        matches = connection.execute(
            f"""
            SELECT
                matches.id AS match_id,
                matches.created_at,
                (
                    SELECT COUNT(*)
                    FROM messages
                    WHERE messages.match_id = matches.id
                      AND messages.receiver_id = ?
                      AND messages.read_at IS NULL
                ) AS unread_count
                {last_message_fields},
                CASE
                    WHEN matches.user_one = ?
                    THEN matches.user_two
                    ELSE matches.user_one
                END AS other_user_id,
                users.name,
                users.age,
                users.gender,
                users.city,
                users.photo_file_id,
                users.description,
                users.quiz_show_title,
                users.furry_badge
            FROM matches
            JOIN users
                ON users.telegram_id =
                    CASE
                        WHEN matches.user_one = ?
                        THEN matches.user_two
                        ELSE matches.user_one
                    END
            WHERE matches.user_one = ?
               OR matches.user_two = ?
            ORDER BY {order_by}
            """,
            (
                telegram_id,
                telegram_id,
                telegram_id,
                telegram_id,
                telegram_id,
            )
        ).fetchall()
        return matches
    finally:
        connection.close()

# ==========================================
# ПОЛУЧИТЬ ОДИН МЭТЧ
# ==========================================

def get_match(
    user_one,
    user_two
):
    if user_one > user_two:
        user_one, user_two = user_two, user_one
    connection = get_connection()
    try:
        match = connection.execute(
            """
            SELECT *
            FROM matches
            WHERE user_one = ?
              AND user_two = ?
            """,
            (
                user_one,
                user_two,
            )
        ).fetchone()
        return match
    finally:
        connection.close()

# ==========================================
# ДОБАВИТЬ СООБЩЕНИЕ
# ==========================================

def add_message(
    match_id,
    sender_id,
    receiver_id,
    text,
    media_type="text",
    media_file_id=None,
    media_data=None,
    media_mime_type=None,
    media_file_name=None,
):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT INTO messages (
                match_id,
                sender_id,
                receiver_id,
                text,
                media_type,
                media_file_id,
                media_data,
                media_mime_type,
                media_file_name
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                match_id,
                sender_id,
                receiver_id,
                text,
                media_type,
                media_file_id,
                media_data,
                media_mime_type,
                media_file_name,
            )
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()

def get_message(match_id, message_id):
    connection = get_connection()
    try:
        return connection.execute(
            "SELECT * FROM messages WHERE match_id = ? AND id = ?",
            (match_id, message_id),
        ).fetchone()
    finally:
        connection.close()

def update_message_media_file_id(message_id, media_file_id):
    connection = get_connection()
    try:
        connection.execute(
            "UPDATE messages SET media_file_id = ? WHERE id = ?",
            (media_file_id, message_id),
        )
        connection.commit()
    finally:
        connection.close()

# ==========================================
# ПОЛУЧИТЬ ИСТОРИЮ ЧАТА
# ==========================================

def get_messages(
    match_id,
    limit=50
):
    connection = get_connection()
    try:
        messages = connection.execute(
            """
            SELECT *
            FROM (
                SELECT
                    id,
                    match_id,
                    sender_id,
                    receiver_id,
                    text,
                    media_type,
                    media_file_id,
                    media_mime_type,
                    media_file_name,
                    created_at,
                    read_at
                FROM messages
                WHERE match_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id ASC
            """,
            (
                match_id,
                limit,
            )
        ).fetchall()
        return messages
    finally:
        connection.close()

def mark_messages_read(match_id, receiver_id):
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE messages
            SET read_at = CURRENT_TIMESTAMP
            WHERE match_id = ? AND receiver_id = ? AND read_at IS NULL
            """,
            (match_id, receiver_id),
        )
        connection.commit()
    finally:
        connection.close()


def _anonymous_preferences_match(target_gender, target_age, target_city, profile):
    if target_gender != "all" and target_gender != profile["gender"]:
        return False
    if target_age is not None and target_age != profile["age"]:
        return False
    if target_city:
        normalized_target_city = " ".join(target_city.split()).casefold()
        normalized_profile_city = " ".join(profile["city"].split()).casefold()
        if normalized_target_city != normalized_profile_city:
            return False
    return True


def _delete_anonymous_chat(connection, chat_id):
    connection.execute(
        "DELETE FROM anonymous_messages WHERE chat_id = ?",
        (chat_id,),
    )
    connection.execute(
        "DELETE FROM anonymous_chat_participants WHERE chat_id = ?",
        (chat_id,),
    )
    connection.execute(
        "DELETE FROM anonymous_chats WHERE id = ?",
        (chat_id,),
    )


def start_anonymous_search(
    user_id,
    target_gender,
    target_age=None,
    target_city=None,
):
    if target_gender not in {"male", "female", "all"}:
        raise ValueError("Choose a valid gender preference.")
    if target_age is not None and (
        type(target_age) is not int or not 18 <= target_age <= 100
    ):
        raise ValueError("Choose an age between 18 and 100.")
    if target_city is not None:
        if not isinstance(target_city, str) or len(target_city.strip()) > 100:
            raise ValueError("City must contain no more than 100 characters.")
        target_city = target_city.strip() or None

    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            """
            SELECT telegram_id, gender, age, city, is_active
            FROM users
            WHERE telegram_id = ?
            """,
            (user_id,),
        ).fetchone()
        if not user:
            raise ValueError("Profile not found.")
        if not user["is_active"]:
            raise ValueError("Activate your profile before searching.")

        active_chat = connection.execute(
            """
            SELECT mine.chat_id
            FROM anonymous_chat_participants AS mine
            WHERE mine.user_id = ?
            """,
            (user_id,),
        ).fetchone()
        if active_chat:
            connection.execute(
                "DELETE FROM anonymous_search_queue WHERE user_id = ?",
                (user_id,),
            )
            connection.commit()
            return {
                "status": "matched",
                "chat_id": active_chat["chat_id"],
                "newly_matched": False,
            }

        connection.execute(
            """
            INSERT INTO anonymous_search_queue (
                user_id, target_gender, target_age, target_city
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                target_gender = excluded.target_gender,
                target_age = excluded.target_age,
                target_city = excluded.target_city,
                created_at = CURRENT_TIMESTAMP
            """,
            (user_id, target_gender, target_age, target_city),
        )
        candidates = connection.execute(
            """
            SELECT
                queue.user_id,
                queue.target_gender,
                queue.target_age,
                queue.target_city,
                users.gender AS profile_gender,
                users.age AS profile_age,
                users.city AS profile_city
            FROM anonymous_search_queue AS queue
            JOIN users ON users.telegram_id = queue.user_id
            WHERE queue.user_id != ?
              AND users.is_active = 1
              AND NOT EXISTS (
                  SELECT 1
                  FROM anonymous_chat_participants
                  WHERE anonymous_chat_participants.user_id = queue.user_id
              )
              AND NOT EXISTS (
                  SELECT 1 FROM blocks
                  WHERE (blocks.blocker_id = ? AND blocks.blocked_id = queue.user_id)
                     OR (blocks.blocker_id = queue.user_id AND blocks.blocked_id = ?)
              )
            ORDER BY queue.created_at, queue.user_id
            """,
            (user_id, user_id, user_id),
        ).fetchall()
        for candidate in candidates:
            candidate_profile = {
                "gender": candidate["profile_gender"],
                "age": candidate["profile_age"],
                "city": candidate["profile_city"],
            }
            own_profile = {
                "gender": user["gender"],
                "age": user["age"],
                "city": user["city"],
            }
            if not _anonymous_preferences_match(
                target_gender,
                target_age,
                target_city,
                candidate_profile,
            ):
                continue
            if not _anonymous_preferences_match(
                candidate["target_gender"],
                candidate["target_age"],
                candidate["target_city"],
                own_profile,
            ):
                continue

            chat_cursor = connection.execute(
                "INSERT INTO anonymous_chats DEFAULT VALUES"
            )
            chat_id = chat_cursor.lastrowid
            connection.executemany(
                """
                INSERT INTO anonymous_chat_participants (user_id, chat_id)
                VALUES (?, ?)
                """,
                ((user_id, chat_id), (candidate["user_id"], chat_id)),
            )
            connection.execute(
                "DELETE FROM anonymous_search_queue WHERE user_id IN (?, ?)",
                (user_id, candidate["user_id"]),
            )
            connection.commit()
            return {
                "status": "matched",
                "chat_id": chat_id,
                "partner_id": candidate["user_id"],
                "newly_matched": True,
            }

        connection.commit()
        return {"status": "searching"}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_anonymous_search_state(user_id):
    connection = get_connection()
    try:
        active_chat = connection.execute(
            """
            SELECT
                mine.chat_id,
                mine.profile_revealed AS my_profile_revealed,
                other.profile_revealed AS partner_profile_revealed,
                (
                    SELECT text FROM anonymous_messages
                    WHERE chat_id = mine.chat_id
                    ORDER BY id DESC LIMIT 1
                ) AS last_message,
                (
                    SELECT COUNT(*) FROM anonymous_messages
                    WHERE chat_id = mine.chat_id
                      AND receiver_id = ?
                      AND read_at IS NULL
                ) AS unread_count
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id AND other.user_id != mine.user_id
            WHERE mine.user_id = ?
            """,
            (user_id, user_id),
        ).fetchone()
        if active_chat:
            return {
                "status": "matched",
                "chat_id": active_chat["chat_id"],
                "last_message": active_chat["last_message"] or "",
                "unread_count": active_chat["unread_count"],
                "my_profile_revealed": bool(active_chat["my_profile_revealed"]),
                "partner_profile_revealed": bool(
                    active_chat["partner_profile_revealed"]
                ),
            }
        queue = connection.execute(
            """
            SELECT target_gender, target_age, target_city, created_at
            FROM anonymous_search_queue
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()
        if queue:
            return {
                "status": "searching",
                "preferences": {
                    "gender": queue["target_gender"],
                    "age": queue["target_age"],
                    "city": queue["target_city"],
                },
                "created_at": queue["created_at"],
            }
        return {"status": "idle"}
    finally:
        connection.close()


def get_anonymous_unread_count(user_id):
    connection = get_connection()
    try:
        result = connection.execute(
            """
            SELECT COUNT(*)
            FROM anonymous_messages
            WHERE receiver_id = ? AND read_at IS NULL
              AND chat_id IN (
                  SELECT chat_id
                  FROM anonymous_chat_participants
                  WHERE user_id = ?
              )
            """,
            (user_id, user_id),
        ).fetchone()
        return result[0]
    finally:
        connection.close()


def get_anonymous_chat(chat_id, user_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                mine.chat_id,
                other.user_id AS partner_id,
                mine.profile_revealed AS my_profile_revealed,
                other.profile_revealed AS partner_profile_revealed
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id AND other.user_id != mine.user_id
            WHERE mine.chat_id = ? AND mine.user_id = ?
            """,
            (chat_id, user_id),
        ).fetchone()
    finally:
        connection.close()


def has_anonymous_profile_reveal(viewer_id, profile_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT 1
            FROM anonymous_chat_participants AS viewer
            JOIN anonymous_chat_participants AS profile
              ON profile.chat_id = viewer.chat_id
            WHERE viewer.user_id = ?
              AND profile.user_id = ?
              AND profile.profile_revealed = 1
            LIMIT 1
            """,
            (viewer_id, profile_id),
        ).fetchone() is not None
    finally:
        connection.close()


def get_anonymous_messages(chat_id, limit=100):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT * FROM (
                SELECT id, sender_id, receiver_id, text, created_at
                FROM anonymous_messages
                WHERE chat_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id
            """,
            (chat_id, limit),
        ).fetchall()
    finally:
        connection.close()


def add_anonymous_message(chat_id, sender_id, text):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        partner = connection.execute(
            """
            SELECT other.user_id AS partner_id
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id AND other.user_id != mine.user_id
            WHERE mine.chat_id = ? AND mine.user_id = ?
            """,
            (chat_id, sender_id),
        ).fetchone()
        if not partner:
            connection.rollback()
            return None
        cursor = connection.execute(
            """
            INSERT INTO anonymous_messages (chat_id, sender_id, receiver_id, text)
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, sender_id, partner["partner_id"], text),
        )
        connection.commit()
        return {
            "message_id": cursor.lastrowid,
            "partner_id": partner["partner_id"],
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def mark_anonymous_messages_read(chat_id, receiver_id):
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE anonymous_messages
            SET read_at = CURRENT_TIMESTAMP
            WHERE chat_id = ? AND receiver_id = ? AND read_at IS NULL
            """,
            (chat_id, receiver_id),
        )
        connection.commit()
    finally:
        connection.close()


def reveal_anonymous_profile(chat_id, user_id):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        chat = connection.execute(
            """
            SELECT other.user_id AS partner_id
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id AND other.user_id != mine.user_id
            WHERE mine.chat_id = ? AND mine.user_id = ?
            """,
            (chat_id, user_id),
        ).fetchone()
        if not chat:
            connection.rollback()
            return None
        connection.execute(
            """
            UPDATE anonymous_chat_participants
            SET profile_revealed = 1
            WHERE chat_id = ? AND user_id = ?
            """,
            (chat_id, user_id),
        )
        connection.commit()
        return chat["partner_id"]
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def cancel_anonymous_search(user_id):
    connection = get_connection()
    try:
        cursor = connection.execute(
            "DELETE FROM anonymous_search_queue WHERE user_id = ?",
            (user_id,),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def close_anonymous_chat(chat_id, user_id):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        chat = connection.execute(
            """
            SELECT other.user_id AS partner_id
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id AND other.user_id != mine.user_id
            WHERE mine.chat_id = ? AND mine.user_id = ?
            """,
            (chat_id, user_id),
        ).fetchone()
        if not chat:
            connection.rollback()
            return None
        _delete_anonymous_chat(connection, chat_id)
        connection.commit()
        return chat["partner_id"]
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def add_system_message(recipient_id, text, notification_key=None):
    connection = get_connection()
    try:
        if notification_key is None:
            cursor = connection.execute(
                """
                INSERT INTO system_messages (recipient_id, text)
                VALUES (?, ?)
                """,
                (recipient_id, text),
            )
            message_id = cursor.lastrowid
        else:
            connection.execute(
                """
                INSERT OR IGNORE INTO system_messages (
                    recipient_id, notification_key, text
                )
                VALUES (?, ?, ?)
                """,
                (recipient_id, notification_key, text),
            )
            row = connection.execute(
                """
                SELECT id
                FROM system_messages
                WHERE recipient_id = ? AND notification_key = ?
                """,
                (recipient_id, notification_key),
            ).fetchone()
            message_id = row["id"]
        connection.commit()
        return message_id
    finally:
        connection.close()

def ensure_system_welcome(recipient_id):
    return add_system_message(
        recipient_id,
        SYSTEM_CHAT_WELCOME,
        notification_key="welcome",
    )

def get_system_messages(recipient_id, limit=100):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT id, text, created_at
            FROM (
                SELECT id, text, created_at
                FROM system_messages
                WHERE recipient_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            ORDER BY id ASC
            """,
            (recipient_id, limit),
        ).fetchall()
    finally:
        connection.close()

def get_system_chat_summary(recipient_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                (
                    SELECT text
                    FROM system_messages
                    WHERE recipient_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                ) AS last_message,
                (
                    SELECT COUNT(*)
                    FROM system_messages
                    WHERE recipient_id = ? AND read_at IS NULL
                ) AS unread_count
            """,
            (recipient_id, recipient_id),
        ).fetchone()
    finally:
        connection.close()

def mark_system_messages_read(recipient_id):
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE system_messages
            SET read_at = CURRENT_TIMESTAMP
            WHERE recipient_id = ? AND read_at IS NULL
            """,
            (recipient_id,),
        )
        connection.commit()
    finally:
        connection.close()


def create_support_request(user_id):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT id
            FROM support_requests
            WHERE user_id = ? AND status = 'open'
            """,
            (user_id,),
        ).fetchone()
        if existing:
            connection.commit()
            return existing["id"]
        cursor = connection.execute(
            "INSERT INTO support_requests (user_id) VALUES (?)",
            (user_id,),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def get_open_support_request(user_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                support_requests.*,
                (
                    SELECT text
                    FROM support_messages
                    WHERE request_id = support_requests.id
                    ORDER BY id DESC
                    LIMIT 1
                ) AS last_message,
                (
                    SELECT COUNT(*)
                    FROM support_messages
                    WHERE request_id = support_requests.id
                      AND sender_id != support_requests.user_id
                      AND read_at IS NULL
                ) AS unread_count
            FROM support_requests
            WHERE user_id = ? AND status = 'open'
            """,
            (user_id,),
        ).fetchone()
    finally:
        connection.close()


def get_support_requests():
    connection = get_connection()
    try:
        rows = connection.execute(
            """
            SELECT
                support_requests.*,
                users.name AS user_name,
                (
                    SELECT text
                    FROM support_messages
                    WHERE request_id = support_requests.id
                    ORDER BY id DESC
                    LIMIT 1
                ) AS last_message,
                (
                    SELECT created_at
                    FROM support_messages
                    WHERE request_id = support_requests.id
                    ORDER BY id DESC
                    LIMIT 1
                ) AS last_message_at,
                (
                    SELECT COUNT(*)
                    FROM support_messages
                    WHERE request_id = support_requests.id
                      AND sender_id = support_requests.user_id
                      AND read_at IS NULL
                ) AS unread_count
            FROM support_requests
            LEFT JOIN users ON users.telegram_id = support_requests.user_id
            ORDER BY
                CASE WHEN support_requests.status = 'open' THEN 0 ELSE 1 END,
                COALESCE(last_message_at, support_requests.created_at) DESC
            """
        ).fetchall()
        return rows
    finally:
        connection.close()


def get_support_request(request_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT support_requests.*, users.name AS user_name
            FROM support_requests
            LEFT JOIN users ON users.telegram_id = support_requests.user_id
            WHERE support_requests.id = ?
            """,
            (request_id,),
        ).fetchone()
    finally:
        connection.close()


def get_support_messages(request_id, limit=100):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT id, request_id, sender_id, text, created_at, read_at
            FROM support_messages
            WHERE request_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (request_id, limit),
        ).fetchall()[::-1]
    finally:
        connection.close()


def add_support_message(request_id, sender_id, text):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        request = connection.execute(
            """
            SELECT user_id
            FROM support_requests
            WHERE id = ? AND status = 'open'
            """,
            (request_id,),
        ).fetchone()
        if not request:
            connection.rollback()
            return None
        cursor = connection.execute(
            """
            INSERT INTO support_messages (request_id, sender_id, text)
            VALUES (?, ?, ?)
            """,
            (request_id, sender_id, text),
        )
        connection.commit()
        return {
            "message_id": cursor.lastrowid,
            "user_id": request["user_id"],
        }
    finally:
        connection.close()


def mark_support_messages_read(request_id, reader_id, is_admin):
    connection = get_connection()
    try:
        request = connection.execute(
            "SELECT user_id FROM support_requests WHERE id = ?",
            (request_id,),
        ).fetchone()
        if not request:
            return
        sender_id = request["user_id"] if is_admin else None
        if is_admin:
            connection.execute(
                """
                UPDATE support_messages
                SET read_at = CURRENT_TIMESTAMP
                WHERE request_id = ? AND sender_id = ? AND read_at IS NULL
                """,
                (request_id, sender_id),
            )
        else:
            connection.execute(
                """
                UPDATE support_messages
                SET read_at = CURRENT_TIMESTAMP
                WHERE request_id = ? AND sender_id != ? AND read_at IS NULL
                """,
                (request_id, reader_id),
            )
        connection.commit()
    finally:
        connection.close()


def get_support_unread_count(user_id, is_admin=False):
    connection = get_connection()
    try:
        if is_admin:
            row = connection.execute(
                """
                SELECT COUNT(*) AS unread_count
                FROM support_messages
                JOIN support_requests
                    ON support_requests.id = support_messages.request_id
                WHERE support_requests.status = 'open'
                  AND support_messages.sender_id = support_requests.user_id
                  AND support_messages.read_at IS NULL
                """
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT COUNT(*) AS unread_count
                FROM support_messages
                JOIN support_requests
                    ON support_requests.id = support_messages.request_id
                WHERE support_requests.user_id = ?
                  AND support_requests.status = 'open'
                  AND support_messages.sender_id != ?
                  AND support_messages.read_at IS NULL
                """,
                (user_id, user_id),
            ).fetchone()
        return row["unread_count"]
    finally:
        connection.close()


def close_support_request(request_id, admin_id):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        support_request = connection.execute(
            """
            SELECT user_id
            FROM support_requests
            WHERE id = ? AND status = 'open'
            """,
            (request_id,),
        ).fetchone()
        if not support_request:
            connection.rollback()
            return False
        connection.execute(
            """
            UPDATE support_requests
            SET status = 'closed',
                closed_at = CURRENT_TIMESTAMP,
                closed_by = ?
            WHERE id = ? AND status = 'open'
            """,
            (admin_id, request_id),
        )
        _record_admin_action(
            connection,
            "close_support_request",
            admin_id,
            support_request["user_id"],
            item_id=request_id,
        )
        connection.commit()
        return True
    finally:
        connection.close()


def add_block(blocker_id, blocked_id):
    if blocker_id == blocked_id:
        return
    connection = get_connection()
    try:
        connection.execute(
            "INSERT OR IGNORE INTO blocks (blocker_id, blocked_id) VALUES (?, ?)",
            (blocker_id, blocked_id),
        )
        connection.execute(
            """
            DELETE FROM likes
            WHERE (from_user = ? AND to_user = ?)
               OR (from_user = ? AND to_user = ?)
            """,
            (blocker_id, blocked_id, blocked_id, blocker_id),
        )
        connection.execute(
            """
            DELETE FROM views
            WHERE (viewer_id = ? AND viewed_id = ?)
               OR (viewer_id = ? AND viewed_id = ?)
            """,
            (blocker_id, blocked_id, blocked_id, blocker_id),
        )
        connection.execute(
            """
            DELETE FROM skips
            WHERE (viewer_id = ? AND skipped_id = ?)
               OR (viewer_id = ? AND skipped_id = ?)
            """,
            (blocker_id, blocked_id, blocked_id, blocker_id),
        )
        match_ids = connection.execute(
            """
            SELECT id FROM matches
            WHERE (user_one = ? AND user_two = ?)
               OR (user_one = ? AND user_two = ?)
            """,
            (blocker_id, blocked_id, blocked_id, blocker_id),
        ).fetchall()
        for match in match_ids:
            connection.execute(
                "DELETE FROM messages WHERE match_id = ?",
                (match["id"],),
            )
        connection.execute(
            """
            DELETE FROM matches
            WHERE (user_one = ? AND user_two = ?)
               OR (user_one = ? AND user_two = ?)
            """,
            (blocker_id, blocked_id, blocked_id, blocker_id),
        )
        anonymous_chat = connection.execute(
            """
            SELECT mine.chat_id
            FROM anonymous_chat_participants AS mine
            JOIN anonymous_chat_participants AS other
              ON other.chat_id = mine.chat_id
            WHERE mine.user_id = ? AND other.user_id = ?
            """,
            (blocker_id, blocked_id),
        ).fetchone()
        if anonymous_chat:
            _delete_anonymous_chat(connection, anonymous_chat["chat_id"])
        connection.commit()
    finally:
        connection.close()

def is_blocked(user_one, user_two):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT 1 FROM blocks
            WHERE (blocker_id = ? AND blocked_id = ?)
               OR (blocker_id = ? AND blocked_id = ?)
            LIMIT 1
            """,
            (user_one, user_two, user_two, user_one),
        ).fetchone() is not None
    finally:
        connection.close()

def add_report(reporter_id, reported_id, reason=""):
    if reporter_id == reported_id:
        return False
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO reports (reporter_id, reported_id, reason)
            VALUES (?, ?, ?)
            """,
            (reporter_id, reported_id, reason),
        )
        if cursor.rowcount:
            connection.execute(
                """
                INSERT INTO bot_statistics_events (event_type)
                VALUES ('report_received')
                """
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()

def is_report_notified(reporter_id, reported_id):
    connection = get_connection()
    try:
        report = connection.execute(
            """
            SELECT notified FROM reports
            WHERE reporter_id = ? AND reported_id = ?
            """,
            (reporter_id, reported_id),
        ).fetchone()
        return bool(report and report["notified"])
    finally:
        connection.close()

def mark_report_notified(reporter_id, reported_id):
    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE reports
            SET notified = 1
            WHERE reporter_id = ? AND reported_id = ?
            """,
            (reporter_id, reported_id),
        )
        connection.commit()
    finally:
        connection.close()


def get_reports(limit=100):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                reports.id,
                reports.reporter_id,
                reporter.name AS reporter_name,
                reports.reported_id,
                reported.name AS reported_name,
                reports.reason,
                reports.created_at
            FROM reports
            LEFT JOIN users AS reporter
                ON reporter.telegram_id = reports.reporter_id
            LEFT JOIN users AS reported
                ON reported.telegram_id = reports.reported_id
            WHERE reports.status = 'pending'
            ORDER BY reports.created_at DESC, reports.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        connection.close()

def dismiss_report(report_id, dismissed_by=None):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        report = connection.execute(
            """
            SELECT id, reporter_id, reported_id, reason
            FROM reports
            WHERE id = ? AND status = 'pending'
            """,
            (report_id,),
        ).fetchone()
        if not report:
            connection.rollback()
            return None

        connection.execute(
            """
            UPDATE reports
            SET status = 'dismissed'
            WHERE id = ? AND status = 'pending'
            """,
            (report_id,),
        )
        if dismissed_by is not None:
            _record_admin_action(
                connection,
                "dismiss_report",
                dismissed_by,
                report["reported_id"],
                report_id=report_id,
                reporter_id=report["reporter_id"],
                report_reason=report["reason"],
            )
        connection.commit()
        return True
    finally:
        connection.close()

# ==========================================
# УДАЛИТЬ МЭТЧ
# ==========================================

def delete_match(
    user_one,
    user_two
):
    if user_one > user_two:
        user_one, user_two = user_two, user_one
    connection = get_connection()
    try:
        match = connection.execute(
            """
            SELECT id
            FROM matches
            WHERE user_one = ?
              AND user_two = ?
            """,
            (
                user_one,
                user_two,
            )
        ).fetchone()
        if match:
            connection.execute(
                """
                DELETE FROM messages
                WHERE match_id = ?
                """,
                (
                    match["id"],
                )
            )
            connection.execute(
                """
                DELETE FROM matches
                WHERE id = ?
                """,
                (
                    match["id"],
                )
            )
            connection.execute(
                """
                DELETE FROM likes
                WHERE (from_user = ? AND to_user = ?)
                   OR (from_user = ? AND to_user = ?)
                """,
                (user_one, user_two, user_two, user_one),
            )
        connection.commit()
        return match is not None
    finally:
        connection.close()

# ==========================================
# УДАЛИТЬ ПОЛЬЗОВАТЕЛЯ
# ==========================================

def delete_user(
    telegram_id
):
    connection = get_connection()
    try:
        # --------------------------------------
        # УДАЛЯЕМ СООБЩЕНИЯ
        # --------------------------------------
        connection.execute(
            """
            DELETE FROM messages
            WHERE sender_id = ?
               OR receiver_id = ?
            """,
            (
                telegram_id,
                telegram_id,
            )
        )
        connection.execute(
            "DELETE FROM system_messages WHERE recipient_id = ?",
            (telegram_id,),
        )
        connection.execute(
            "DELETE FROM anonymous_search_queue WHERE user_id = ?",
            (telegram_id,),
        )
        anonymous_chat_ids = connection.execute(
            """
            SELECT chat_id
            FROM anonymous_chat_participants
            WHERE user_id = ?
            """,
            (telegram_id,),
        ).fetchall()
        for chat in anonymous_chat_ids:
            _delete_anonymous_chat(connection, chat["chat_id"])

        # --------------------------------------
        # УДАЛЯЕМ ЛАЙКИ
        # --------------------------------------
        connection.execute(
            """
            DELETE FROM likes
            WHERE from_user = ?
               OR to_user = ?
            """,
            (
                telegram_id,
                telegram_id,
            )
        )

        # --------------------------------------
        # УДАЛЯЕМ ПРОСМОТРЫ
        # --------------------------------------
        connection.execute(
            """
            DELETE FROM views
            WHERE viewer_id = ?
               OR viewed_id = ?
            """,
            (
                telegram_id,
                telegram_id,
            )
        )

        connection.execute(
            """
            DELETE FROM skips
            WHERE viewer_id = ? OR skipped_id = ?
            """,
            (telegram_id, telegram_id),
        )
        connection.execute(
            """
            DELETE FROM blocks
            WHERE blocker_id = ? OR blocked_id = ?
            """,
            (telegram_id, telegram_id),
        )
        connection.execute(
            """
            DELETE FROM reports
            WHERE reporter_id = ? OR reported_id = ?
            """,
            (telegram_id, telegram_id),
        )
        connection.execute(
            """
            DELETE FROM feed_comments
            WHERE author_id = ?
               OR post_id IN (
                    SELECT id FROM feed_posts WHERE author_id = ?
               )
            """,
            (telegram_id, telegram_id),
        )
        connection.execute(
            "DELETE FROM feed_posts WHERE author_id = ?",
            (telegram_id,),
        )

        # --------------------------------------
        # НАХОДИМ МЭТЧИ
        # --------------------------------------
        match_ids = connection.execute(
            """
            SELECT id
            FROM matches
            WHERE user_one = ?
               OR user_two = ?
            """,
            (
                telegram_id,
                telegram_id,
            )
        ).fetchall()

        # --------------------------------------
        # УДАЛЯЕМ СООБЩЕНИЯ МЭТЧЕЙ
        # --------------------------------------
        for match in match_ids:
            connection.execute(
                """
                DELETE FROM messages
                WHERE match_id = ?
                """,
                (
                    match["id"],
                )
            )
            post_ids = connection.execute(
                "SELECT id FROM feed_posts WHERE author_id = ?",
                (telegram_id,),
            ).fetchall()
            for post in post_ids:
                connection.execute(
                    "DELETE FROM feed_reports WHERE post_id = ?",
                    (post["id"],),
                )
            connection.execute(
                "DELETE FROM feed_reports WHERE reporter_id = ?",
                (telegram_id,),
            )
            connection.execute(
                "DELETE FROM feed_posts WHERE author_id = ?",
                (telegram_id,),
            )
            connection.execute(
                "DELETE FROM user_bans WHERE telegram_id = ? OR banned_by = ?",
                (telegram_id, telegram_id),
            )

        connection.execute(
            "DELETE FROM quiz_results WHERE user_id = ?",
            (telegram_id,),
        )
        connection.execute(
            "DELETE FROM quiz_sessions WHERE user_id = ?",
            (telegram_id,),
        )

        connection.execute(
            "DELETE FROM quiz_results WHERE user_id = ?",
            (telegram_id,),
        )
        connection.execute(
            "DELETE FROM quiz_sessions WHERE user_id = ?",
            (telegram_id,),
        )

        # --------------------------------------
        # УДАЛЯЕМ МЭТЧИ
        # --------------------------------------
        connection.execute(
            """
            DELETE FROM matches
            WHERE user_one = ?
               OR user_two = ?
            """,
            (
                telegram_id,
                telegram_id,
            )
        )

        # --------------------------------------
        # УДАЛЯЕМ ПОЛЬЗОВАТЕЛЯ
        # --------------------------------------
        cursor = connection.execute(
            """
            DELETE FROM users
            WHERE telegram_id = ?
            """,
            (
                telegram_id,
            )
        )

        if cursor.rowcount:
            connection.execute(
                """
                INSERT INTO bot_statistics_events (event_type)
                VALUES ('profile_deleted')
                """
            )
            connection.execute(
                "DELETE FROM bot_statistics_seen_users WHERE telegram_id = ?",
                (telegram_id,),
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def get_feed_posts(viewer_id, board, limit=50):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                feed_posts.id,
                feed_posts.board,
                feed_posts.content,
                feed_posts.created_at,
                feed_posts.author_id,
                feed_posts.is_anonymous,
                users.name AS author_name,
                users.gender AS author_gender,
                users.quiz_show_title,
                users.furry_badge,
                (
                    SELECT CAST(ROUND(
                        100.0 * quiz_results.score / quiz_results.total_questions
                    ) AS INTEGER)
                    FROM quiz_results
                    WHERE quiz_results.user_id = users.telegram_id
                    ORDER BY
                        CAST(ROUND(
                            100.0 * quiz_results.score / quiz_results.total_questions
                        ) AS INTEGER) DESC,
                        quiz_results.score DESC,
                        quiz_results.created_at ASC
                    LIMIT 1
                ) AS quiz_percent,
                users.photo_file_id,
                users.photo_file_ids,
                COUNT(feed_comments.id) AS comment_count
            FROM feed_posts
            JOIN users ON users.telegram_id = feed_posts.author_id
            LEFT JOIN feed_comments ON feed_comments.post_id = feed_posts.id
            WHERE feed_posts.board = ?
              AND NOT EXISTS (
                    SELECT 1 FROM blocks
                    WHERE (blocks.blocker_id = ? AND blocks.blocked_id = feed_posts.author_id)
                       OR (blocks.blocker_id = feed_posts.author_id AND blocks.blocked_id = ?)
              )
            GROUP BY feed_posts.id
            ORDER BY feed_posts.created_at DESC, feed_posts.id DESC
            LIMIT ?
            """,
            (board, viewer_id, viewer_id, limit),
        ).fetchall()
    finally:
        connection.close()


def create_feed_post(author_id, board, content, is_anonymous=False):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT INTO feed_posts (author_id, board, content, is_anonymous)
            VALUES (?, ?, ?, ?)
            """,
            (author_id, board, content, int(is_anonymous)),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def has_public_feed_post(author_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT 1
            FROM feed_posts
            WHERE author_id = ? AND is_anonymous = 0
            LIMIT 1
            """,
            (author_id,),
        ).fetchone() is not None
    finally:
        connection.close()


def get_feed_post(post_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                feed_posts.id,
                feed_posts.board,
                feed_posts.content,
                feed_posts.created_at,
                feed_posts.author_id,
                feed_posts.is_anonymous,
                users.name AS author_name,
                users.gender AS author_gender
            FROM feed_posts
            JOIN users ON users.telegram_id = feed_posts.author_id
            WHERE feed_posts.id = ?
            """,
            (post_id,),
        ).fetchone()
    finally:
        connection.close()


def get_feed_comments(viewer_id, post_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                feed_comments.id,
                feed_comments.post_id,
                feed_comments.author_id,
                feed_comments.content,
                feed_comments.is_anonymous,
                feed_comments.created_at,
                users.name AS author_name,
                users.gender AS author_gender,
                users.quiz_show_title,
                users.furry_badge,
                (
                    SELECT CAST(ROUND(
                        100.0 * quiz_results.score / quiz_results.total_questions
                    ) AS INTEGER)
                    FROM quiz_results
                    WHERE quiz_results.user_id = users.telegram_id
                    ORDER BY
                        CAST(ROUND(
                            100.0 * quiz_results.score / quiz_results.total_questions
                        ) AS INTEGER) DESC,
                        quiz_results.score DESC,
                        quiz_results.created_at ASC
                    LIMIT 1
                ) AS quiz_percent,
                users.photo_file_id,
                users.photo_file_ids
            FROM feed_comments
            JOIN users ON users.telegram_id = feed_comments.author_id
            WHERE feed_comments.post_id = ?
              AND NOT EXISTS (
                    SELECT 1 FROM blocks
                    WHERE (blocks.blocker_id = ? AND blocks.blocked_id = feed_comments.author_id)
                       OR (blocks.blocker_id = feed_comments.author_id AND blocks.blocked_id = ?)
              )
            ORDER BY feed_comments.created_at, feed_comments.id
            """,
            (post_id, viewer_id, viewer_id),
        ).fetchall()
    finally:
        connection.close()


def create_feed_comment(author_id, post_id, content, is_anonymous=False):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT INTO feed_comments (post_id, author_id, content, is_anonymous)
            VALUES (?, ?, ?, ?)
            """,
            (post_id, author_id, content, int(is_anonymous)),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def delete_feed_post(post_id, author_id, is_admin=False):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        post = connection.execute(
            "SELECT author_id FROM feed_posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        if not post or (post["author_id"] != author_id and not is_admin):
            connection.rollback()
            return False
        cursor = connection.execute(
            "DELETE FROM feed_posts WHERE id = ?",
            (post_id,),
        )
        if cursor.rowcount:
            connection.execute(
                "DELETE FROM feed_comments WHERE post_id = ?", (post_id,)
            )
            if is_admin:
                _record_admin_action(
                    connection,
                    "delete_post",
                    author_id,
                    post["author_id"],
                    item_id=post_id,
                )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def delete_feed_comment(comment_id, author_id, is_admin=False):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        comment = connection.execute(
            "SELECT author_id FROM feed_comments WHERE id = ?",
            (comment_id,),
        ).fetchone()
        if (
            not comment
            or (comment["author_id"] != author_id and not is_admin)
        ):
            connection.rollback()
            return False
        cursor = connection.execute(
            "DELETE FROM feed_comments WHERE id = ?",
            (comment_id,),
        )
        if cursor.rowcount and is_admin:
            _record_admin_action(
                connection,
                "delete_comment",
                author_id,
                comment["author_id"],
                item_id=comment_id,
            )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def quiz_account_status(telegram_id, month_key, is_admin=False):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            """
            SELECT quiz_attempts_remaining, quiz_last_refill_month,
                   quiz_show_title
            FROM users
            WHERE telegram_id = ?
            """,
            (telegram_id,),
        ).fetchone()
        if not user:
            connection.rollback()
            return None
        if is_admin:
            connection.commit()
            return {
                "attempts_remaining": None,
                "unlimited_attempts": True,
                "show_title": bool(user["quiz_show_title"]),
            }
        attempts = user["quiz_attempts_remaining"]
        if user["quiz_last_refill_month"] != month_key:
            if attempts == 0:
                attempts = 1
            connection.execute(
                """
                UPDATE users
                SET quiz_attempts_remaining = ?,
                    quiz_last_refill_month = ?
                WHERE telegram_id = ?
                """,
                (attempts, month_key, telegram_id),
            )
        connection.commit()
        return {
            "attempts_remaining": attempts,
            "unlimited_attempts": False,
            "show_title": bool(user["quiz_show_title"]),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def start_quiz_session(
    telegram_id,
    session_id,
    questions_json,
    month_key,
    is_admin=False,
):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            """
            SELECT quiz_attempts_remaining, quiz_last_refill_month
            FROM users
            WHERE telegram_id = ?
            """,
            (telegram_id,),
        ).fetchone()
        if not user:
            connection.rollback()
            return None
        if is_admin:
            connection.execute(
                """
                INSERT INTO quiz_sessions (session_id, user_id, questions_json)
                VALUES (?, ?, ?)
                """,
                (session_id, telegram_id, questions_json),
            )
            connection.commit()
            return {
                "started": True,
                "attempts_remaining": None,
                "unlimited_attempts": True,
            }
        attempts = user["quiz_attempts_remaining"]
        if user["quiz_last_refill_month"] != month_key:
            if attempts == 0:
                attempts = 1
        if attempts <= 0:
            connection.execute(
                """
                UPDATE users
                SET quiz_last_refill_month = ?
                WHERE telegram_id = ?
                """,
                (month_key, telegram_id),
            )
            connection.commit()
            return {
                "started": False,
                "attempts_remaining": 0,
                "unlimited_attempts": False,
            }
        attempts -= 1
        connection.execute(
            """
            UPDATE users
            SET quiz_attempts_remaining = ?,
                quiz_last_refill_month = ?
            WHERE telegram_id = ?
            """,
            (attempts, month_key, telegram_id),
        )
        connection.execute(
            """
            INSERT INTO quiz_sessions (session_id, user_id, questions_json)
            VALUES (?, ?, ?)
            """,
            (session_id, telegram_id, questions_json),
        )
        connection.commit()
        return {
            "started": True,
            "attempts_remaining": attempts,
            "unlimited_attempts": False,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def finish_quiz_session(session_id, telegram_id, score, total_questions):
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        session = connection.execute(
            """
            SELECT session_id
            FROM quiz_sessions
            WHERE session_id = ? AND user_id = ?
            """,
            (session_id, telegram_id),
        ).fetchone()
        if not session:
            connection.rollback()
            return None
        connection.execute(
            """
            INSERT INTO quiz_results (user_id, score, total_questions)
            VALUES (?, ?, ?)
            """,
            (telegram_id, score, total_questions),
        )
        connection.execute(
            "DELETE FROM quiz_sessions WHERE session_id = ?",
            (session_id,),
        )
        connection.commit()
        return get_quiz_best_result(telegram_id)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_quiz_best_result(telegram_id):
    connection = get_connection()
    try:
        return connection.execute(
            """
            SELECT
                score,
                total_questions,
                CAST(ROUND(100.0 * score / total_questions) AS INTEGER) AS percent
            FROM quiz_results
            WHERE user_id = ?
            ORDER BY percent DESC, score DESC, created_at ASC
            LIMIT 1
            """,
            (telegram_id,),
        ).fetchone()
    finally:
        connection.close()


def get_quiz_rating(telegram_id):
    connection = get_connection()
    try:
        result = connection.execute(
            """
            SELECT
                users.quiz_show_title,
                (
                    SELECT CAST(ROUND(100.0 * score / total_questions) AS INTEGER)
                    FROM quiz_results
                    WHERE user_id = users.telegram_id
                    ORDER BY
                        CAST(ROUND(100.0 * score / total_questions) AS INTEGER) DESC,
                        score DESC,
                        created_at ASC
                    LIMIT 1
                ) AS percent
            FROM users
            WHERE users.telegram_id = ?
            """,
            (telegram_id,),
        ).fetchone()
        if not result or result["percent"] is None:
            return None
        return {
            "percent": result["percent"],
            "show_title": bool(result["quiz_show_title"]),
        }
    finally:
        connection.close()


def get_quiz_leaderboard(gender=None, excluded_user_id=None):
    connection = get_connection()
    try:
        query = """
            WITH best_results AS (
                SELECT
                    user_id,
                    MAX(CAST(ROUND(100.0 * score / total_questions) AS INTEGER)) AS percent,
                    MAX(score) AS score,
                    MAX(total_questions) AS total_questions
                FROM quiz_results
                GROUP BY user_id
            )
            SELECT
                users.telegram_id,
                users.name,
                users.gender,
                users.quiz_show_title,
                users.furry_badge,
                best_results.score,
                best_results.total_questions,
                best_results.percent
            FROM best_results
            JOIN users ON users.telegram_id = best_results.user_id
        """
        conditions = []
        parameters = []
        if gender in {"male", "female"}:
            conditions.append("users.gender = ?")
            parameters.append(gender)
        excluded_user_ids = (
            (excluded_user_id,)
            if isinstance(excluded_user_id, int)
            else tuple(excluded_user_id or ())
        )
        if excluded_user_ids:
            placeholders = ", ".join("?" for _ in excluded_user_ids)
            conditions.append(f"users.telegram_id NOT IN ({placeholders})")
            parameters.extend(excluded_user_ids)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY best_results.percent DESC, best_results.score DESC, users.name COLLATE NOCASE"
        return connection.execute(query, parameters).fetchall()
    finally:
        connection.close()


def delete_quiz_results(telegram_id):
    connection = get_connection()
    try:
        cursor = connection.execute(
            "DELETE FROM quiz_results WHERE user_id = ?",
            (telegram_id,),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()


def update_quiz_title_visibility(telegram_id, visible):
    connection = get_connection()
    try:
        cursor = connection.execute(
            "UPDATE users SET quiz_show_title = ? WHERE telegram_id = ?",
            (int(visible), telegram_id),
        )
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()