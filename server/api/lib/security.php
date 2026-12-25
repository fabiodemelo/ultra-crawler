<?php
// Ultra Crawler license API: rate limits, test mode and mail.
// Adapted from the CloudUp API (cloudUP/server/api/lib/security.php).
declare(strict_types=1);
defined('ULTRACRAWLER_API') || exit;

// ---------------------------------------------------------------- rate limits

/** Every rate-limited action: [limit, window seconds]. */
const RATE_LIMITS = [
    'license-start'  => [5, 3600],  // license/start: emailed codes
    'license-finish' => [10, 900],  // license/finish: code guesses
];

function rl_bucket(string $action, string $kind, string $value): string
{
    return $action . ':' . $kind . ':'
        . substr(hash_hmac('sha256', $kind . ':' . $value, secret('rate-limit')), 0, 40);
}

/** 429 if the bucket is full. Sliding window over logged hits. */
function rl_check(string $action, string $kind, string $value): void
{
    [$limit, $window] = RATE_LIMITS[$action];
    $now = time();
    $row = q(
        'SELECT COUNT(*) AS n, MIN(at) AS first FROM rate_limits WHERE bucket = ? AND at > ?',
        [rl_bucket($action, $kind, $value), $now - $window],
    )->fetch();
    if ((int) $row['n'] >= $limit) {
        $retry = max(1, (int) $row['first'] + $window - $now);
        throw new HttpError(429, 'rate_limited', 'Too many attempts. Try again later.', ['retry_after' => $retry]);
    }
}

function rl_hit(string $action, string $kind, string $value): void
{
    q('INSERT INTO rate_limits (bucket, at) VALUES (?, ?)', [rl_bucket($action, $kind, $value), time()]);
}

/** Check and count a request from this client's IP. */
function rl_ip(string $action): void
{
    rl_check($action, 'ip', ip_key());
    rl_hit($action, 'ip', ip_key());
}

// ---------------------------------------------------------------- test mode

/** Throwaway addresses used by server/tests/license_test.py. Never emailed. */
function is_test_email(string $email): bool
{
    return (bool) preg_match('/^ultracrawler-test\+[a-z0-9]{1,40}@demelos\.com$/D', $email);
}

/** True only for a test address AND the X-UltraCrawler-Test header matching
 *  TEST_SECRET from the env file. Then responses carry the emailed code. */
function test_mode(string $email): bool
{
    return is_test_email($email) && test_header_ok();
}

function test_header_ok(): bool
{
    $secret = cfg('TEST_SECRET');
    return strlen($secret) >= 32 && hash_equals($secret, header_value('X-UltraCrawler-Test'));
}

/** POST test/reset-limits {emails: [...]}: clears this IP's and the test
 *  addresses' rate-limit buckets. 404 unless the test header is right. */
function h_test_reset_limits(): array
{
    $emails = body()['emails'] ?? null;
    if (!test_header_ok() || !is_array($emails) || count($emails) > 50) {
        throw new HttpError(404, 'not_found', 'Not found.');
    }
    $buckets = [];
    foreach (array_keys(RATE_LIMITS) as $action) {
        $buckets[] = rl_bucket($action, 'ip', ip_key());
        foreach ($emails as $e) {
            if (!is_string($e) || !is_test_email($e)) {
                throw new HttpError(404, 'not_found', 'Not found.');
            }
            $buckets[] = rl_bucket($action, 'email', $e);
        }
    }
    $marks = implode(',', array_fill(0, count($buckets), '?'));
    q("DELETE FROM rate_limits WHERE bucket IN ($marks)", $buckets);
    return [204, null];
}

// ---------------------------------------------------------------- housekeeping

/** Runs on about 1 in 50 requests: drops expired rows. */
function housekeeping(): void
{
    $now = time();
    q('DELETE FROM license_codes WHERE expires_at <= ?', [dt($now)]);
    q('DELETE FROM rate_limits WHERE at <= ?', [$now - 3600]);
}
