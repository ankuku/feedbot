# Baby Feed & Care Monitor Bot (Telegram)

[![CI & OpenWrt Release](https://github.com/ankuku/feedbot/actions/workflows/ci-release.yml/badge.svg)](https://github.com/ankuku/feedbot/actions/workflows/ci-release.yml)
[![GitHub Release](https://img.shields.io/github/v/release/ankuku/feedbot?color=0ea5e9)](https://github.com/ankuku/feedbot/releases)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![OpenWrt](https://img.shields.io/badge/OpenWrt-24.10%20Ready-00B5E2?logo=openwrt&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ED?logo=docker&logoColor=white)
![Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(stdlib)-2EA44F)
![License](https://img.shields.io/badge/License-MIT-EAB308)

A lightweight, **self-hosted baby tracker** and **Telegram baby feeding log** for two or more caregivers. Designed as a zero-dependency **OpenWrt Telegram bot** and Docker-ready **baby sleep and diaper tracker**, it logs feeds (mL), diapers, sleep/wake duration, and poops in SQLite with inline button menus ("floaters"), clean chat auto-cleanup, and dark-mode PNG charts.

---

## Features

- **Group-first inline menus ("floaters"):**
  - **🍼 Feed:** Choose **Formula** (`20–120 mL` presets or custom) or **Breast milk** (**Amount in mL** or **Duration in min**: `5–20 min` presets or custom).
  - **🧷 Diaper** (with optional **Weight in grams**), **😴 Sleep**, **☀️ Wake up** (calculates sleep duration), **💩 Poop**, and **💊 Meds** (**Vitamin D**, **Acetaminophen**, **Simethicone**, **Ibuprofen**, **Gripe Water**, or **Other**).
  - **Time selection:** Single screen with **🕒 Now**, quick offsets (`-5m`, `-10m`, `-15m`, `-30m`, `-1h`), and **⌨️ Other** (type `18:30`, `6:30 PM`, `-45m`).
  - **Optional details:** Add a **💬 Comment** after any entry (or tap **⏭️ Skip** in 1 tap).
- **📊 Today:** Daily totals (including **total sleep duration** and nursing minutes) + **time since last** for each category (e.g. `1h 15m ago`).
- **⚙️ More:**
  - **📊 Charts** (`/chart`): pure-Python PNG charts (**7, 14, and 30 days**) + 7-day Unicode text charts for **Feed**, **Sleep**, **Diapers**, **Poops**, and **Meds**
  - **📈 7-Day Summary** (`/week`)
  - **📤 Export CSV** (sends a `.csv` of all logged events straight to the chat)
  - **💾 Backup DB** (sends `baby_tracker.db` on demand, plus **automatic weekly backup** every 7 days)
  - **↩️ Undo Last** (`/undo`) & **🗑️ Delete Entry** (tap any of the last 8 entries to remove a specific mistake)
- **Clutter-free chat:** Edits menus in place, deletes temporary prompts/inputs, and keeps **1 summary line per entry + 1 floater** at the bottom.
- **Zero external dependencies:** Uses only Python 3's standard library (`urllib.request`, `sqlite3`, `json`, `zlib`), auto-detecting the system/router timezone (falling back to **GMT/UTC**, or configurable via `TIMEZONE` in `.env`).

> [!NOTE]
> Designed for **3 AM readability** and **standardized tracking**: almost every action is **simple taps with presets** so caregivers spend less time typing and produce clean, consistent data for charts and pediatric visits. See [CHANGELOG.md](CHANGELOG.md) for what's new in `v0.3.0`.

---

## Visual Preview

Generated **100% locally** by the bot's pure-Python PNG renderer (`babyfeedbot/charts.py`), shown below with sample data:

![14-Day Feed Intake Chart](docs/sample_chart_14d.png)

<details>
<summary>Sample 7-Day Unicode Text Chart &amp; Today Summary</summary>

```text
📉 7-Day Feed Chart (GMT)
Nov 24 ███████░ 690 mL
Nov 25 ███████░ 640 mL
Nov 26 ███████░ 700 mL
Nov 27 ████████ 740 mL
Nov 28 ███████░ 680 mL
Nov 29 ████████ 720 mL
Nov 30 ████████ 760 mL
```

```text
📊 Summary for Nov 30, 2026 (GMT)
• 🍼 Feeds: 6 (760 mL)
• 🧷 Diapers: 5
• 💩 Poops: 2
• 😴 Sleeps: 3 | ☀️ Wakes: 3

Latest (time since):
• 🍼 Feed (120 mL): 1h 45m ago (9:15 PM GMT, Alice)
• 🧷 Diaper: 50m ago (10:10 PM GMT, Bob)
```

</details>

---

## Why Telegram?

- **Inline button floaters & in-place editing:** Caregivers can tap presets (`20–120 mL`, `-5m`..`-1h`) with one thumb at 3 AM without typing, and old menus clean up automatically.
- **Native group chats + outbound-only polling:** Works seamlessly in a shared family group with zero open router ports or public webhooks.
- **Free & zero-lock-in:** Creating a bot via `@BotFather` takes ~1 minute with no business verification or per-message fees.

*(Support for other platforms such as Signal or WhatsApp may be considered in the future if there is enough community demand.)*

---

## Privacy & Security Model

```mermaid
flowchart LR
    C["Caregivers (Telegram Group)"] <-->|"Encrypted Chat"| TG["Telegram Bot API (HTTPS)"]
    TG <-->|"Outbound Long-Polling Only (No Open Ports)"| R["Your Router / Docker / PC (SQLite DB)"]

    style C fill:#1e293b,stroke:#475569,color:#e2e8f0
    style TG fill:#0f172a,stroke:#334155,color:#94a3b8
    style R fill:#134e4a,stroke:#0f766e,color:#e2e8f0
```

- **Outbound-only connection:** The bot uses Telegram `getUpdates` long-polling over HTTPS. **No inbound ports are opened** on your router or firewall.
- **Why each family creates their own bot:** A Telegram bot token maps 1-to-1 to a `@username`. Running two servers with the same token causes `409 Conflict` or split updates. By creating your own bot in `@BotFather` and hosting this code on your own hardware, **your baby's data never leaves your server and Telegram**.
- **Group allowlist (`ALLOWED_CHAT_IDS`):** Restricts the bot to only your specific family group(s); all other chats and DMs are silently ignored.

> [!TIP]
> Set `ALLOWED_CHAT_IDS` in `.env` after running `/chatid` in your group so only your family's group can interact with your bot instance.

---

## 1. Create Your Telegram Bot (`@BotFather`)

1. Open Telegram and message **[@BotFather](https://t.me/BotFather)**.
2. Send `/newbot` and follow the prompts:
   - **Display Name:** e.g. `Baby Tracker`
   - **Username:** must be globally unique and end in `bot`, e.g. `myfamily_baby_bot`
3. Copy the **HTTP API Token** `@BotFather` gives you (looks like `123456789:ABCdef...`).
4. **Disable Group Privacy** (so caregivers can type custom amounts/times without tapping "Reply"):
   - In `@BotFather`, send `/mybots` → select your bot → **Bot Settings** → **Group Privacy** → **Turn off**.
5. Add your bot to your **Telegram caregiver group**.
6. **Promote the bot to Group Admin** with **Delete Messages** enabled (you can turn off all other admin permissions). This lets the bot delete temporary `/menu` commands and typed inputs to keep the chat clean, and refreshes the Group Privacy setting.

---

## 2. Configure Environment Variables (`.env`)

Copy `.env.example` to `.env` in the project root:

```ini
# Required: Token from @BotFather
TELEGRAM_BOT_TOKEN=123456789:REPLACE_WITH_YOUR_BOTFATHER_TOKEN

# Optional (recommended): Comma-separated Telegram chat/group IDs allowed to use the bot.
# Leave blank initially, send /chatid in your group, then paste the ID here and restart.
ALLOWED_CHAT_IDS=

# Optional: Display & daily-summary timezone.
# Leave blank to auto-detect the system/router timezone (falls back to GMT/UTC if unavailable).
# Examples: UTC, America/New_York, Europe/London, Asia/Kolkata
TIMEZONE=
```

### Getting your `ALLOWED_CHAT_IDS`
1. Start the bot with `ALLOWED_CHAT_IDS=` left blank.
2. In your Telegram group, send `/chatid`.
3. The bot replies with a negative number (e.g. `-1001234567890`).
4. Put `ALLOWED_CHAT_IDS=-1001234567890` into your `.env` file and restart the bot.

> [!IMPORTANT]
> If you later promote a normal group to a supergroup (e.g., when changing admin/history settings), Telegram changes its `chat_id` to `-100...`. Check your logs or run `/chatid` again and update `ALLOWED_CHAT_IDS`.

---

## 3A. Hosting 24/7 on OpenWrt (e.g. Raspberry Pi)

### Option 1: Install via `.ipk` package
Build the `.ipk` locally (auto-detects version from the latest Git tag, or download it from GitHub Releases):
```bash
sh deploy/openwrt/build_ipk.sh
```
Copy and install on your OpenWrt router (`opkg` automatically installs the Python stdlib dependencies):
```sh
opkg update
opkg install /tmp/babyfeedbot_*_all.ipk
vi /root/babyfeedbot/.env   # Add TELEGRAM_BOT_TOKEN (and optional ALLOWED_CHAT_IDS / TIMEZONE)
/etc/init.d/babyfeedbot start
```

### Option 2: Manual copy + installer script
The `deploy/openwrt/` directory provides `procd` + `opkg` Python 3 stdlib scripts (no `pip` needed).

1. **Copy the app to your OpenWrt router** (replace `<ROUTER_IP>` with e.g. `192.168.1.1`):
   ```bash
   ssh root@<ROUTER_IP> "mkdir -p /root/babyfeedbot"
   scp -r bot.py babyfeedbot deploy .env.example root@<ROUTER_IP>:/root/babyfeedbot/
   ```
   *(If Dropbear SSH complains about sftp, use `scp -O -r ...`.)*

2. **Create `.env` on the router and lock permissions:**
   ```bash
   ssh root@<ROUTER_IP> "cp /root/babyfeedbot/.env.example /root/babyfeedbot/.env && chmod 600 /root/babyfeedbot/.env"
   ```
   Edit `/root/babyfeedbot/.env` on the router (`vi /root/babyfeedbot/.env`) and paste your `TELEGRAM_BOT_TOKEN`.

3. **Run the OpenWrt installer:**
   ```bash
   ssh root@<ROUTER_IP> "sh /root/babyfeedbot/deploy/openwrt/install_on_openwrt.sh"
   ```
   This installs `python3-light`, `python3-sqlite3`, `python3-openssl`, `python3-urllib`, `python3-email`, `python3-logging`, and `python3-codecs`, installs `/etc/init.d/babyfeedbot`, enables auto-start on boot, and starts the service.

4. **Check status & logs:**
   ```bash
   ssh root@<ROUTER_IP> "/etc/init.d/babyfeedbot status && logread -e python3 | tail -n 15"
   ```

---

## 3B. Hosting on Linux / macOS / Raspberry Pi OS

You can run the exact same zero-dependency bot with any Python 3.11+ installation:

```bash
cp .env.example .env
# Edit .env and add your TELEGRAM_BOT_TOKEN
python3 bot.py
```

---

## 3C. Hosting with Docker (`amd64` / `arm64` / OpenWrt Docker)

The `deploy/docker/` setup uses `python:3.11-alpine` (~50 MB) and persists `baby_tracker.db` in `/data`:

```bash
cp .env.example .env
# Edit .env and add your TELEGRAM_BOT_TOKEN
docker compose -f deploy/docker/docker-compose.yml up -d --build
```

Or run the multi-arch image published by `.github/workflows/docker.yml`:
```bash
docker run -d --name babyfeedbot --restart unless-stopped \
  --env-file .env \
  -v "$(pwd)/data:/data" \
  ghcr.io/<owner>/<repo>:latest
```

---

## Bot Commands

| Command | Action |
| --- | --- |
| `/menu` or `/start` | Post the main floater menu |
| `/feed` | Jump to Feed type selection (Formula / Breast milk) |
| `/diaper` | Log a diaper change (with optional weight) |
| `/sleep` | Log sleep start |
| `/wake` | Log wake up (computes sleep duration) |
| `/poop` | Log poop |
| `/meds` | Log vitamin D or medicine |
| `/today` | Show today's summary + total sleep + time since last |
| `/week` | Show 7-day summary |
| `/chart` | Show charts (Feed, Sleep, Diapers, Poops, Meds) |
| `/undo` | Remove the most recent entry |
| `/chatid` | Print the current group's `chat_id` |

---

## SQLite Database Schema (`baby_tracker.db`)

All events are stored in `events` for easy querying and future charting (`pandas`, `matplotlib`, etc.):

| Column | Type | Description |
| --- | --- | --- |
| `id` | `INTEGER` | Auto-incrementing primary key |
| `chat_id` | `INTEGER` | Telegram group/chat ID |
| `user_id` | `INTEGER` | Telegram user ID of caregiver |
| `user_name` | `TEXT` | Caregiver display name |
| `event_type` | `TEXT` | `feed`, `diaper`, `sleep`, `wake`, `poop`, or `meds` |
| `feed_source` | `TEXT` | `formula` or `breast_milk` (`NULL` for non-feeds) |
| `amount_ml` | `REAL` | Feed volume in mL (`NULL` for non-volume events) |
| `duration_min` | `REAL` | Nursing duration in minutes (`NULL` if not timed) |
| `weight_g` | `REAL` | Optional diaper weight in grams |
| `med_name` | `TEXT` | Medicine or supplement name (`NULL` for non-meds) |
| `med_dose` | `TEXT` | Standardized or custom dose (`NULL` if skipped/non-meds) |
| `comment` | `TEXT` | Optional caregiver note |
| `event_time_utc` | `TEXT` | ISO-8601 UTC timestamp |
| `event_time_est` | `TEXT` | ISO-8601 configured-timezone timestamp |
| `created_at_utc` | `TEXT` | ISO-8601 UTC insertion timestamp |

---

## Engineering Highlights

- **Zero-dependency runtime:** Custom `zlib`/`struct` PNG encoder, `multipart/form-data` uploader, and `sqlite3` persistence using only Python's standard library (no `pip` wheels or external chart APIs).
- **Router-first footprint:** Packages into an architecture-independent ~15 KB OpenWrt `.ipk` (`procd` service + `conffiles` preservation) or a ~50 MB multi-arch (`amd64`/`arm64`) Alpine container.
- **Hardened by design:** Outbound-only HTTPS long-polling (zero open WAN ports), IPv4 DNS pinning, `ALLOWED_CHAT_IDS` allowlist, and parameterized SQLite queries.
- **Automated CI/CD:** Separate GitHub Actions pipelines for unit tests, tag-driven OpenWrt `.ipk` releases, and multi-arch Docker image publishing, with zero hardcoded version strings.

---

## Project Structure

```text
.
├── bot.py                     # Entrypoint, polling loop, weekly auto-backup
├── babyfeedbot/               # Zero-dependency bot package
│   ├── __init__.py
│   ├── charts.py              # Pure-Python PNG (7d/14d/30d) & Unicode chart generator
│   ├── config.py              # .env loader & ALLOWED_CHAT_IDS allowlist
│   ├── db.py                  # SQLite schema, summaries, CSV export, delete-by-ID
│   ├── formatters.py          # Today/week summaries & Markdown escaping
│   ├── handlers.py            # Message, callback, and group-join handlers
│   ├── keyboards.py           # Inline floater keyboards
│   ├── tg_client.py           # Stdlib Telegram Bot API client (IPv4-pinned)
│   └── time_utils.py          # System/configured TZ (GMT fallback) + manual parser
├── deploy/
│   ├── docker/                # Multi-arch Alpine Dockerfile & Compose
│   │   ├── Dockerfile
│   │   └── docker-compose.yml
│   └── openwrt/               # OpenWrt procd init, installer, & .ipk builder
│       ├── babyfeedbot.init
│       ├── build_ipk.sh
│       └── install_on_openwrt.sh
├── tests/
│   └── test_core.py           # Unit tests
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## Roadmap & Ideas

- **Visual Charts:** Generate daily mL intake, sleep-window, and diaper-frequency PNG plots straight from `baby_tracker.db`.
- **Smart Reminders:** Optional gentle nudges if a feed hasn't been logged in a while.
- **Custom Presets:** Configurable mL/oz presets and timezone via `.env`.

---

## Contributing

Pull requests, bug reports, and new parent quality-of-life ideas are always welcome! If you adapt this for another router, timezone, or charting script, feel free to open a PR or share your setup.

---

## License

Released under the [MIT License](LICENSE): free to use, modify, and self-host for your family or community.

---

## Built for 3 AM Peace of Mind

No ads, no subscriptions, no cloud lock-in, and no squinting at a spreadsheet while holding a sleepy baby in one arm. Just one tap, one clean log line, and back to sleep.

If this little router-powered helper saves you and your partner a few groggy arguments over *"Wait, did we feed at 2:15 or 2:45?"*, star the repo, fork it, and make it your own. Happy parenting! 🍼👶✨

