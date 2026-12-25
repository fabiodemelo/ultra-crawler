<?php
// Ultra Crawler license API: configuration, database, HTTP and validation helpers.
// Adapted from the CloudUp API (cloudUP/server/api/lib/core.php).
declare(strict_types=1);
defined('ULTRACRAWLER_API') || exit;

const DEFAULT_ENV_FILE = '/home/demelos.com/ultracrawler-api.env';
const DEFAULT_LOG_FILE = '/home/demelos.com/ultracrawler-api.log';
const API_PREFIX = '/tools/ultracrawler/api/v1/';

const MAX_BODY_BYTES = 8192;                 // the API only takes an email and a code
const CODE_TTL = 1800;                       // emailed codes: 30 minutes
const CODE_MAX_ATTEMPTS = 5;

final class HttpError extends Exception
{
    public function __construct(
        public readonly int $status,
        public readonly string $error,
        string $message,
        public readonly array $extra = [],
    ) {
        parent::__construct($message);
    }
}

/** Raw bytes to bind as a binary parameter. */
final class Bin
{
    public function __construct(public readonly string $bytes) {}
}

// ---------------------------------------------------------------- config

function cfg(string $key, string $default = ''): string
{
    static $c = null;
    if ($c === null) {
        $path = getenv('ULTRACRAWLER_ENV_FILE') ?: DEFAULT_ENV_FILE;
        $lines = @file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES);
        if ($lines === false) {
            $c = [];
            throw new RuntimeException('config file unreadable');
        }
        $c = [];
        foreach ($lines as $line) {
            $line = trim($line);
            if ($line === '' || $line[0] === '#') {
                continue;
            }
            $eq = strpos($line, '=');
            if ($eq === false) {
                continue;
            }
            $c[trim(substr($line, 0, $eq))] = trim(substr($line, $eq + 1));
        }
    }
    return $c[$key] ?? $default;
}

/** A purpose-bound key derived from SERVER_SECRET. */
function secret(string $purpose): string
{
    $s = cfg('SERVER_SECRET');
    if (strlen($s) < 32) {
        throw new RuntimeException('SERVER_SECRET missing or short');
    }
    return hash_hmac('sha256', 'ultracrawler-' . $purpose, $s, true);
}

// ---------------------------------------------------------------- logging

function request_id(): string
{
    static $id = null;
    return $id ??= bin2hex(random_bytes(6));
}

/** Errors only. Never pass request bodies, keys, tokens or codes here. */
function log_error(string $msg): void
{
    try {
        $file = cfg('LOG_FILE', DEFAULT_LOG_FILE);
    } catch (Throwable) {
        $file = DEFAULT_LOG_FILE;
    }
    $line = gmdate('Y-m-d\TH:i:s\Z') . ' ' . request_id() . ' '
        . str_replace(["\r", "\n"], ' ', $msg) . "\n";
    @file_put_contents($file, $line, FILE_APPEND | LOCK_EX);
}

// ---------------------------------------------------------------- database

function db(): PDO
{
    static $pdo = null;
    if ($pdo === null) {
        $dsn = sprintf(
            'mysql:host=%s;dbname=%s;charset=utf8mb4',
            cfg('DB_HOST', 'localhost'),
            cfg('DB_NAME', 'ultracrawler'),
        );
        $pdo = new PDO($dsn, cfg('DB_USER'), cfg('DB_PASS'), [
            PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_EMULATE_PREPARES => false,
            PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
            PDO::ATTR_STRINGIFY_FETCHES => false,
        ]);
        $pdo->exec("SET time_zone = '+00:00'");
    }
    return $pdo;
}

function q(string $sql, array $params = []): PDOStatement
{
    $st = db()->prepare($sql);
    $i = 1;
    foreach ($params as $p) {
        if ($p instanceof Bin) {
            $st->bindValue($i, $p->bytes, PDO::PARAM_LOB);
        } elseif (is_int($p)) {
            $st->bindValue($i, $p, PDO::PARAM_INT);
        } elseif ($p === null) {
            $st->bindValue($i, null, PDO::PARAM_NULL);
        } else {
            $st->bindValue($i, (string) $p, PDO::PARAM_STR);
        }
        $i++;
    }
    $st->execute();
    return $st;
}

/** DATETIME string (UTC) for a unix time. */
function dt(?int $t = null): string
{
    return gmdate('Y-m-d H:i:s', $t ?? time());
}

/** Unix time from a DATETIME string (UTC). */
function ts(string $dt): int
{
    return (int) (new DateTimeImmutable($dt, new DateTimeZone('UTC')))->getTimestamp();
}

// ---------------------------------------------------------------- HTTP

function body(): array
{
    static $b = null;
    if ($b !== null) {
        return $b;
    }
    $in = fopen('php://input', 'rb');
    $raw = $in ? stream_get_contents($in, MAX_BODY_BYTES + 1) : '';
    if ($raw === false) {
        $raw = '';
    }
    if (strlen($raw) > MAX_BODY_BYTES) {
        throw new HttpError(413, 'too_large', 'The request is too large.');
    }
    if (trim($raw) === '') {
        return $b = [];
    }
    try {
        $v = json_decode($raw, true, 8, JSON_THROW_ON_ERROR);
    } catch (JsonException) {
        throw new HttpError(400, 'invalid_request', 'The body must be a JSON object.');
    }
    if (!is_array($v) || ($v !== [] && array_is_list($v))) {
        throw new HttpError(400, 'invalid_request', 'The body must be a JSON object.');
    }
    return $b = $v;
}

function field(array $b, string $name): mixed
{
    if (!array_key_exists($name, $b)) {
        throw new HttpError(400, 'invalid_request', "Missing field: $name.");
    }
    return $b[$name];
}

function bad(string $name): never
{
    throw new HttpError(400, 'invalid_request', "Invalid field: $name.");
}

function header_value(string $name): string
{
    $key = 'HTTP_' . strtoupper(str_replace('-', '_', $name));
    $v = $_SERVER[$key] ?? $_SERVER['REDIRECT_' . $key] ?? null;
    if ($v === null && function_exists('getallheaders')) {
        foreach (getallheaders() as $k => $val) {
            if (strcasecmp($k, $name) === 0) {
                $v = $val;
                break;
            }
        }
    }
    return is_string($v) ? $v : '';
}

const CLOUDFLARE_RANGES = [
    '173.245.48.0/20', '103.21.244.0/22', '103.22.200.0/22', '103.31.4.0/22',
    '141.101.64.0/18', '108.162.192.0/18', '190.93.240.0/20', '188.114.96.0/20',
    '197.234.240.0/22', '198.41.128.0/17', '162.158.0.0/15', '104.16.0.0/13',
    '104.24.0.0/14', '172.64.0.0/13', '131.0.72.0/22',
    '2400:cb00::/32', '2606:4700::/32', '2803:f800::/32', '2405:b500::/32',
    '2405:8100::/32', '2a06:98c0::/29', '2c0f:f248::/32',
];

function ip_in_cidr(string $ip, string $cidr): bool
{
    [$net, $bits] = explode('/', $cidr);
    $a = @inet_pton($ip);
    $n = @inet_pton($net);
    if ($a === false || $n === false || strlen($a) !== strlen($n)) {
        return false;
    }
    $bits = (int) $bits;
    $bytes = intdiv($bits, 8);
    if (substr($a, 0, $bytes) !== substr($n, 0, $bytes)) {
        return false;
    }
    $rem = $bits % 8;
    if ($rem === 0) {
        return true;
    }
    $mask = (0xFF << (8 - $rem)) & 0xFF;
    return (ord($a[$bytes]) & $mask) === (ord($n[$bytes]) & $mask);
}

/** The client's address. Trusts CF-Connecting-IP only from Cloudflare's edge. */
function client_ip(): string
{
    $ip = (string) ($_SERVER['REMOTE_ADDR'] ?? '');
    $cf = header_value('CF-Connecting-IP');
    if ($cf !== '' && filter_var($cf, FILTER_VALIDATE_IP)) {
        foreach (CLOUDFLARE_RANGES as $r) {
            if (ip_in_cidr($ip, $r)) {
                return $cf;
            }
        }
    }
    return $ip;
}

/** Rate-limit key for the client: the IPv4 address, or the IPv6 /64. */
function ip_key(): string
{
    $ip = client_ip();
    $bin = @inet_pton($ip);
    if ($bin !== false && strlen($bin) === 16) {
        return bin2hex(substr($bin, 0, 8)) . '::/64';
    }
    return $ip;
}

// ---------------------------------------------------------------- validation

function v_email(mixed $v): string
{
    if (!is_string($v)) {
        bad('email');
    }
    $e = strtolower(trim($v));
    if ($e === '' || strlen($e) > 254 || preg_match('/[^\x21-\x7e]/', $e)
        || filter_var($e, FILTER_VALIDATE_EMAIL) === false) {
        bad('email');
    }
    return $e;
}

function v_code(mixed $v): string
{
    if (!is_string($v) || !preg_match('/^[0-9]{6}$/D', $v)) {
        bad('code');
    }
    return $v;
}
