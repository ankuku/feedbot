#!/bin/sh
# Build an architecture-independent OpenWrt .ipk package (no OpenWrt SDK needed).
set -e

PKG_NAME="babyfeedbot"
PKG_ARCH="all"

if [ -n "${1:-}" ]; then
    PKG_VERSION="$1"
    FILE_TAG="$1"
elif command -v git >/dev/null 2>&1 && git describe --tags --abbrev=0 >/dev/null 2>&1; then
    PKG_VERSION="$(git describe --tags --abbrev=0 | sed 's/^v//')"
    FILE_TAG="$PKG_VERSION"
else
    PKG_VERSION="$(date -u +%Y%m%d)"
    FILE_TAG="latest"
fi

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)"
DIST_DIR="$REPO_ROOT/dist"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

CTRL_DIR="$WORK_DIR/control"
DATA_DIR="$WORK_DIR/data"
mkdir -p "$CTRL_DIR" "$DATA_DIR/root/babyfeedbot/babyfeedbot" "$DATA_DIR/etc/init.d" "$DIST_DIR"

# 1. Populate data files
cp "$REPO_ROOT/bot.py" "$DATA_DIR/root/babyfeedbot/bot.py"
cp "$REPO_ROOT/.env.example" "$DATA_DIR/root/babyfeedbot/.env.example"
cp "$REPO_ROOT/babyfeedbot/"*.py "$DATA_DIR/root/babyfeedbot/babyfeedbot/"
cp "$SCRIPT_DIR/babyfeedbot.init" "$DATA_DIR/etc/init.d/babyfeedbot"
chmod 755 "$DATA_DIR/etc/init.d/babyfeedbot"

# 2. Create control metadata
cat > "$CTRL_DIR/control" <<EOF
Package: $PKG_NAME
Version: $PKG_VERSION
Architecture: $PKG_ARCH
Maintainer: Kumar Ankush <synthaseatp@gmail.com>
Section: utils
Priority: optional
Depends: python3-light, python3-sqlite3, python3-openssl, python3-urllib, python3-email, python3-logging, python3-codecs
Description: Lightweight Telegram group bot for tracking baby feeds, diapers, sleep, and poop.
EOF

cat > "$CTRL_DIR/conffiles" <<EOF
/root/babyfeedbot/.env
EOF

cat > "$CTRL_DIR/postinst" <<'EOF'
#!/bin/sh
[ -n "$IPKG_INSTROOT" ] && exit 0
[ -f /root/babyfeedbot/.env ] || cp /root/babyfeedbot/.env.example /root/babyfeedbot/.env
chmod 600 /root/babyfeedbot/.env
/etc/init.d/babyfeedbot enable
echo "Edit /root/babyfeedbot/.env with your TELEGRAM_BOT_TOKEN, then run: /etc/init.d/babyfeedbot start"
exit 0
EOF
chmod 755 "$CTRL_DIR/postinst"

cat > "$CTRL_DIR/prerm" <<'EOF'
#!/bin/sh
[ -n "$IPKG_INSTROOT" ] && exit 0
/etc/init.d/babyfeedbot stop 2>/dev/null || true
/etc/init.d/babyfeedbot disable 2>/dev/null || true
exit 0
EOF
chmod 755 "$CTRL_DIR/prerm"

# 3. Pack .ipk (OpenWrt opkg tar.gz format)
printf '2.0\n' > "$WORK_DIR/debian-binary"
tar --numeric-owner --owner=0 --group=0 -C "$CTRL_DIR" -czf "$WORK_DIR/control.tar.gz" .
tar --numeric-owner --owner=0 --group=0 -C "$DATA_DIR" -czf "$WORK_DIR/data.tar.gz" .

OUT_IPK="$DIST_DIR/${PKG_NAME}_${FILE_TAG}_${PKG_ARCH}.ipk"
tar --numeric-owner --owner=0 --group=0 -C "$WORK_DIR" -czf "$OUT_IPK" ./debian-binary ./control.tar.gz ./data.tar.gz

echo "Built: $OUT_IPK"
