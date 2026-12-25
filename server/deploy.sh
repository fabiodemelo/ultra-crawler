#!/usr/bin/env bash
# Deploy the Ultra Crawler free license API to demelos.com.
#
#   server/deploy.sh   first run creates the database, DB user and env file,
#                      the dm-ultracrawler product in dmadmin and its intake key;
#                      every run applies schema.sql (idempotent), lints the PHP
#                      on the server and swaps the new code into place.
#
# Needs the `demelos` ssh alias with passwordless sudo for the ssh user.
# Never prints secrets: they are generated on the server and stay there.
# Adapted from cloudUP/server/deploy.sh.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SSH=(ssh -o RemoteCommand=none -o BatchMode=yes -o LogLevel=ERROR demelos)

HOME_DIR=/home/demelos.com
DEST=$HOME_DIR/public_html/tools/ultracrawler/api/v1
ENV_FILE=$HOME_DIR/ultracrawler-api.env
LOG_FILE=$HOME_DIR/ultracrawler-api.log
STAGE=$HOME_DIR/.ultracrawler-api-stage
DMADMIN_ENV=$HOME_DIR/admin-portal/backend/.env
PHP=/usr/local/lsws/lsphp83/bin/php
WEB_USER=demel3276
PRODUCT=dm-ultracrawler

echo "==> database, DB user, env file, log file and license product (first run only)"
"${SSH[@]}" "bash -s" <<REMOTE
set -euo pipefail
if sudo -n test -f '$ENV_FILE'; then
  echo "    env file exists; leaving credentials alone"
else
  DMADMIN_DB=\$(sudo -n grep '^DB_NAME=' '$DMADMIN_ENV' | cut -d= -f2-)
  [ -n "\$DMADMIN_DB" ] || { echo "dmadmin database name not found" >&2; exit 1; }
  DB_PASS=\$(openssl rand -hex 24)
  SERVER_SECRET=\$(openssl rand -hex 32)
  TEST_SECRET=\$(openssl rand -hex 32)
  INTAKE_KEY=dmk_\$(openssl rand -hex 24)
  INTAKE_HASH=\$(printf '%s' "\$INTAKE_KEY" | sha256sum | cut -d' ' -f1)
  sudo -n mysql <<SQL
CREATE DATABASE IF NOT EXISTS ultracrawler CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'ultracrawler'@'localhost' IDENTIFIED BY '\$DB_PASS';
ALTER USER 'ultracrawler'@'localhost' IDENTIFIED BY '\$DB_PASS';
GRANT SELECT, INSERT, UPDATE, DELETE ON ultracrawler.* TO 'ultracrawler'@'localhost';
FLUSH PRIVILEGES;
INSERT IGNORE INTO \\\`\$DMADMIN_DB\\\`.dmadmin_products (key_slug, name, type, status, trial_days, notes)
  VALUES ('$PRODUCT', 'Ultra Crawler', 'desktop_app', 'active', 0,
          'Desktop web crawler for listings. Free license issued on email verification (www.demelos.com/tools/ultracrawler/).');
INSERT INTO \\\`\$DMADMIN_DB\\\`.dmadmin_intake_keys (product, api_key_hash, is_active)
  VALUES ('$PRODUCT', '\$INTAKE_HASH', 1)
  ON DUPLICATE KEY UPDATE api_key_hash = VALUES(api_key_hash), is_active = 1;
SQL
  printf '%s\n' \
    '# Ultra Crawler license API (Ultra Crawler/server). Owner $WEB_USER, mode 0600.' \
    'DB_HOST=localhost' \
    'DB_NAME=ultracrawler' \
    'DB_USER=ultracrawler' \
    "DB_PASS=\$DB_PASS" \
    '# HMAC key for code hashes and rate-limit buckets. Changing it invalidates live codes.' \
    "SERVER_SECRET=\$SERVER_SECRET" \
    '# Header secret for server/tests/license_test.py (ultracrawler-test+*@demelos.com only).' \
    '# Leave empty to switch test mode off.' \
    "TEST_SECRET=\$TEST_SECRET" \
    '# dmadmin intake key for product $PRODUCT (dmadmin keeps only its SHA-256).' \
    "DMADMIN_INTAKE_KEY=\$INTAKE_KEY" \
    'LOG_FILE=$LOG_FILE' \
    | sudo -n -u $WEB_USER sh -c 'umask 077; cat > "\$1"' sh '$ENV_FILE'
  echo "    created database ultracrawler, product $PRODUCT, its intake key and $ENV_FILE"
fi
sudo -n -u $WEB_USER sh -c 'umask 077; touch "\$1"; chmod 600 "\$1" "\$2"' sh '$LOG_FILE' '$ENV_FILE'
REMOTE

echo "==> schema"
"${SSH[@]}" "sudo -n mysql ultracrawler" < "$HERE/schema.sql"

echo "==> upload and lint"
"${SSH[@]}" "sudo -n -u $WEB_USER rm -rf '$STAGE' && sudo -n -u $WEB_USER mkdir -p '$STAGE'"
COPYFILE_DISABLE=1 tar -C "$HERE/api" --no-xattrs --exclude '.DS_Store' --exclude '._*' -czf - . \
  | "${SSH[@]}" "sudo -n -u $WEB_USER tar -C '$STAGE' -xzf - --no-same-owner --no-same-permissions"
"${SSH[@]}" "bash -s" <<REMOTE
set -euo pipefail
cd '$STAGE'
for f in \$(sudo -n -u $WEB_USER find . -name '*.php'); do
  sudo -n -u $WEB_USER $PHP -l "\$f" >/dev/null
done
sudo -n -u $WEB_USER find . -type d -exec chmod 755 {} +
sudo -n -u $WEB_USER find . -type f -exec chmod 644 {} +
REMOTE

echo "==> swap into $DEST"
"${SSH[@]}" "bash -s" <<REMOTE
set -euo pipefail
sudo -n -u $WEB_USER mkdir -p '$(dirname "$DEST")'
sudo -n -u $WEB_USER chmod 755 '$(dirname "$DEST")'
sudo -n -u $WEB_USER rm -rf '$STAGE.old'
if sudo -n test -d '$DEST'; then sudo -n -u $WEB_USER mv '$DEST' '$STAGE.old'; fi
sudo -n -u $WEB_USER mv '$STAGE' '$DEST'
sudo -n -u $WEB_USER rm -rf '$STAGE.old'
REMOTE

echo "==> smoke test"
# An empty body must come back as a JSON 400 from index.php (nothing is emailed).
out=$(curl -s -w ' %{http_code}' -X POST -H 'Content-Type: application/json' \
  -A 'Ultra Crawler-Deploy/1' --data '{}' \
  https://www.demelos.com/tools/ultracrawler/api/v1/license/start)
echo "    POST license/start {} -> $out"
case "$out" in *'"invalid_request"'*' 400') ;; *) exit 1 ;; esac
