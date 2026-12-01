#!/bin/sh
set -e

APP_DIR="/root/babyfeedbot"

echo "[1/3] Updating opkg and installing Python 3 stdlib modules..."
opkg update
opkg install python3-light python3-sqlite3 python3-openssl python3-urllib python3-email python3-logging python3-codecs

echo "[2/3] Installing procd init script..."
cp "$APP_DIR/babyfeedbot.init" /etc/init.d/babyfeedbot
chmod +x /etc/init.d/babyfeedbot

echo "[3/3] Enabling and starting babyfeedbot service..."
/etc/init.d/babyfeedbot enable
/etc/init.d/babyfeedbot restart

echo "Done! Check status with: /etc/init.d/babyfeedbot status && logread -e babyfeedbot"
