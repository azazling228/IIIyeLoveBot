# Telegram Mini App setup

The Mini App is served by the same process as the bot and reads the same SQLite
database. Deploy the bot and Mini App together, with the existing persistent
`/app/data` volume mounted for the database.

Use the repository `Dockerfile` for deployment. It runs `python bot.py`; do not
set a Node.js build or start command. The Mini App's `app.js` is a browser
script, not a Node server entry point.

Set `MINI_APP_URL` to the public HTTPS root URL of the deployed service, for
example `https://dating.example.com`. The hosting platform should pass its
assigned listening port in `PORT`; the app binds to `0.0.0.0` on that port.
The Mini App button is added to the bot's main keyboard when `MINI_APP_URL` is
configured. Restart the bot and send `/start` to refresh the keyboard.
The bot also sets Telegram's persistent chat-menu button to open the Mini App
on startup.

To make the app available from the bot profile and a direct Telegram link, open
`@BotFather`, choose `/mybots` and this bot, then open **Bot Settings →
Configure Mini App** and set the deployed HTTPS URL as the **Main Mini App**.
Telegram generates a direct link in the form
`https://t.me/<bot_username>/<short_name>`. Users can add a one-tap home-screen
shortcut from the app's profile settings on supported Telegram clients.

Install dependencies from `requirements.txt` when deploying. The web server
also exposes `/healthz` for a hosting-platform health check.

Run exactly one bot process for this bot token. Multiple replicas or a second
polling service can compete for Telegram `getUpdates` and cause flood control.

Telegram's signed `initData` is verified by the server on every API request.
Requests without a valid Telegram launch context are rejected. Profile
discovery, likes, matches, and messages use the same database tables as the
bot, so matches and chat history stay shared. The Mini App also lets users edit
their name, city, and description; profile photos can still be changed in the
Telegram bot. Deleting a match from the Mini App removes its shared match and
message records, so the chat disappears from both the app and bot.
The Mini App opens on a forum-style feed with separate Парни, Девушки, Все, and
ШУЕ boards. Only users of the corresponding gender can publish on Парни or
Девушки; anyone can publish on Все or ШУЕ, and all users can comment on posts.
Authors can choose anonymous or public posting. Public posts show the author's
profile photo and name, both of which open the profile; anonymous posts hide the
author identity and photo. Comments can also be anonymous or public; public
comment authors link to their profiles. Users can delete their own posts and
comments. Public profile views opened from the feed or comments offer a like or
a like with a message.
Profile statistics show current matches and the lifetime number of received
likes. Existing likes are used as the initial count during migration; likes
removed before this counter existed cannot be reconstructed. Search gender and
age-range preferences can be updated from the discovery tab and are shared with
the Telegram bot. Profile preferences are grouped under Settings. The
light/dark choice and one of the Frutiger Aero de ШУЕ, Здравый неон, or Винтаж
357 visual styles are saved in the user's Mini App browser storage. Fonts are
served from the Mini App's static `fonts` directory.
Vintage buttons use the bundled Yeseva One font (SIL Open Font License;
license text is in `miniapp/fonts/OFL-Yeseva-One.txt`). Ornamental frames for
Vintage cards and grouped actions are served as `miniapp/vintage-panel-frame.svg`;
short-card wave frames are served as `miniapp/vintage-wave-frame.svg`.
The profile editor can request Telegram's location permission to suggest a
city. After an in-app confirmation, exact coordinates are sent to OpenStreetMap
Nominatim for reverse geocoding and saved in a private file at
`/app/data/private_user_locations.json`, outside the repository and the Mini
App's static directory. The file is not exposed by any bot or Mini App route;
only the suggested city is returned to the app. Deleting an account removes its
saved coordinates as well.
The persistent `/app/data` volume must remain private and must never be copied
into source control or included in deployment artifacts.

The profile page also provides notification preferences, a per-user incoming
message filter, and pause/delete controls. Pausing hides a profile from
discovery without deleting its matches or chats. Deleting a profile removes its
database records and associated matches and messages; it cannot remove messages
already delivered to Telegram chat histories. The public `/legal` page contains
the service rules and privacy information. Notification preferences are
respected by both the Mini App and bot notification handlers.
The Mini App exposes the Reports section to the Telegram IDs configured in
`BOT_ADMIN_ID`. Set one ID or separate multiple IDs with commas, for example
`BOT_ADMIN_ID=123456789,987654321`; each report links to both the reporter and
the reported profile.
Profile reports collect a preset reason or a custom explanation and show it in
the admin report list. Admins can apply a timed or permanent ban, optionally
include a reason shown to the user, review active bans, and remove a ban from
the Mini App. Ban durations are one hour, one day, three days, one week, one
month, or permanent.
Both chat interfaces support text, photo, and audio messages. Mini App
attachments up to 20 MB are stored with the shared message history; Telegram
media sent directly in the bot is referenced by its Telegram file ID. Incoming
chat notifications use the sender's profile name rather than their Telegram
account display name.
Users can optionally attach one text message (up to 500 characters) to a like
from the discovery screen. The recipient sees it in the like notification and
can respond with a mutual like or a separate message.

The quiz and leaderboard are available in the Mini App. New and existing
profiles start with two attempts; from then on, one attempt is granted on the
first quiz/profile request in a new Moscow calendar month only when the user has
zero attempts left. The quiz stores the best result, and deleting the result
does not restore attempts. Quiz question and answer order is shuffled for every
attempt; answer keys remain server-side. Leaderboard ranks are split into all
users, men, and women. Quiz results and title visibility use new SQLite tables
and columns created by the normal database migration.
