-- Ultra Crawler free license API (v1). MariaDB 10.11, InnoDB, utf8mb4.
-- Idempotent: every statement can run again on a live database.
-- Apply with: sudo -n mysql ultracrawler < schema.sql   (server/deploy.sh does this)

-- Sliding-window rate limit log. bucket = "<action>:<ip|email>:<HMAC of the
-- value>", so neither IPs nor emails are stored here in the clear.
CREATE TABLE IF NOT EXISTS rate_limits (
  id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  bucket  VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  at      INT UNSIGNED NOT NULL,              -- unix time
  PRIMARY KEY (id),
  KEY ix_rate_limits_bucket_at (bucket, at),
  KEY ix_rate_limits_at (at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- One live 6-digit code per email, HMAC only. The license itself lives in the
-- demelos license server (dmadmin), product "dm-ultracrawler".
CREATE TABLE IF NOT EXISTS license_codes (
  email       VARCHAR(254) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
  code_hash   BINARY(32)       NOT NULL,
  expires_at  DATETIME         NOT NULL,
  attempts    TINYINT UNSIGNED NOT NULL DEFAULT 0,
  created_at  DATETIME         NOT NULL,
  PRIMARY KEY (email),
  KEY ix_license_codes_expires (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
