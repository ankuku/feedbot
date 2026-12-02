# Changelog

All notable changes to this project are documented here.

## [0.3.2] - 2026-12-02

### Changed
- Removed redundant `Back` buttons from all inline menus (odd-numbered menus now use a full-width `Cancel` button).
- Restored `-5m`, `-10m`, `-15m`, `-30m`, `-1h` alongside `Now`, `Other`, and `Cancel` in the single-screen time panel.
- Simplified breast milk nursing duration presets to `5`, `10`, `15`, `20` min + `Other`.
- Updated Ibuprofen icon to `🩹`.

## [0.3.1] - 2026-12-01

### Changed
- Combined `Now`, quick time offsets (`-5m`, `-10m`, `-15m`, `-20m`), and `Other` into a single 4x2 time selection panel.

## [0.3.0] - 2026-12-01

### Added
- **Formula vs. Breast milk feed tracking:** Choose `Formula` (`20-120 mL` or custom) or `Breast milk` (`Amount in mL` or `Duration in min`: `5-30 min` presets or custom).
- **Meds & Supplements (`💊 Meds` / `/meds`):** Presets for `Vitamin D`, `Acetaminophen`, `Simethicone`, `Ibuprofen`, `Gripe Water`, or `Other`, with standardized per-med dose presets (`1 drop (400 IU)`, `0.3 mL (1 dose)`, `1.25 mL`, etc.) and `Other dose`.
- **Optional post-time details:** Add a `Comment` to any entry (or tap `Skip`), plus optional `Weight (g)` for diaper logs.
- **Total Sleep on `📊 Today`:** Automatically pairs `sleep` and `wake` logs to show total daily sleep duration alongside nursing minutes.
- **Multi-metric charts (`/chart`):** Pure-Python PNG (`7d`, `14d`, `30d`) and 7-day Unicode text charts for `Feed (mL)`, `Sleep (hrs)`, `Diapers`, `Poops`, and `Meds`.
- **Non-destructive SQLite migration:** Automatically upgrades existing `baby_tracker.db` files with `feed_source`, `duration_min`, `weight_g`, `med_name`, `med_dose`, and `comment` columns.

### Changed
- Renamed `Manual` time option to `Other` across menus and prompts.
- Improved cleanup of all user-typed inputs (times, amounts, weights, meds, comments) and added warning logs if Telegram rejects message deletion.

## [0.2.1] - 2026-12-01

### Fixed
- Resilient router-reboot startup: moved command registration inside the retry loop and retry every 30s for up to 10 minutes (`RETRY_INTERVAL_SECS`, `STARTUP_TIMEOUT_SECS`, `BACKUP_INTERVAL_DAYS` overridable via `.env`).
- Clamped and validated integer `.env` overrides against typos and negative values.
- Replaced em dashes with standard punctuation across docs and bot strings.

## [0.2.0] - 2026-12-01

### Added
- Pure-Python PNG (`7d`, `14d`, `30d`) and Unicode feed charts (`/chart`).
- System/router timezone auto-detection (with `GMT/UTC` fallback and `TIMEZONE` override).
- Multi-arch (`amd64`/`arm64`) Alpine Docker setup (`deploy/docker/`) and dedicated Docker CI/CD workflow.
- OpenWrt `.ipk` packager (`deploy/openwrt/build_ipk.sh`) with dynamic Git-tag versioning.
