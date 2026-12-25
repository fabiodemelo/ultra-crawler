<?php
// Ultra Crawler license API: the two emails (code, then license key), sent as
// HTML with a plain-text part. Layout follows the Bidas emails: a white card
// with the logo, a large code box and a footer.
declare(strict_types=1);
defined('ULTRACRAWLER_API') || exit;

const MAIL_FROM = 'Ultra - Web Crawler <noreply@demelos.com>';
const MAIL_ENVELOPE_FROM = 'noreply@demelos.com';
const MAIL_LOGO = 'https://www.demelos.com/tools/ultracrawler/email-logo.png';
const MAIL_SUPPORT = 'support@demelos.com';
const MAIL_P = 'margin:0 0 14px;font-size:15px;line-height:1.6;color:#14112b;';
const MAIL_MUTED = 'margin:10px 0 0;text-align:center;font-size:13px;line-height:1.5;color:#6f6a86;';

// ---------------------------------------------------------------- queue

/** Queue an email; sent after the response is flushed, so the reply time
 *  doesn't show whether an email went out. */
function queue_mail(string $to, string $subject, string $text, string $html): void
{
    $GLOBALS['ultracrawler_mail'][] = [$to, $subject, $text, $html];
}

function send_queued_mail(): void
{
    foreach ($GLOBALS['ultracrawler_mail'] ?? [] as [$to, $subject, $text, $html]) {
        if (is_test_email($to)) {
            continue; // test addresses never get mail
        }
        $boundary = 'ms-' . bin2hex(random_bytes(12));
        $headers = implode("\r\n", [
            'From: ' . MAIL_FROM,
            'Reply-To: ' . MAIL_SUPPORT,
            'MIME-Version: 1.0',
            "Content-Type: multipart/alternative; boundary=\"$boundary\"",
            'Auto-Submitted: auto-generated',
        ]);
        if (!@mail($to, $subject, mime_body($boundary, $text, $html), $headers, '-f ' . MAIL_ENVELOPE_FROM)) {
            log_error('mail() failed');
        }
    }
    $GLOBALS['ultracrawler_mail'] = [];
}

/** multipart/alternative: plain text first, HTML last (the preferred part).
 *  Base64 keeps long HTML lines within the mail line limit. */
function mime_body(string $boundary, string $text, string $html): string
{
    $part = static fn (string $type, string $body): string =>
        "--$boundary\r\nContent-Type: $type; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        . chunk_split(base64_encode($body)) . "\r\n";
    return $part('text/plain', $text) . $part('text/html', $html) . "--$boundary--\r\n";
}

// ---------------------------------------------------------------- layout

function h(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_HTML5, 'UTF-8');
}

/** The shared card: logo and name, the content, then the footer. */
function email_frame(string $content): string
{
    $page = h(ULTRACRAWLER_PAGE);
    $support = h(MAIL_SUPPORT);
    $logo = h(MAIL_LOGO);
    $year = gmdate('Y');
    return <<<HTML
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light only">
</head>
<body style="margin:0;background:#f4f3fa;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#14112b;-webkit-text-size-adjust:100%;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f3fa;padding:32px 16px;">
    <tr><td align="center">
      <table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;padding:32px;box-shadow:0 1px 3px rgba(20,17,43,0.08);">
        <tr><td>
          <table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 24px;">
            <tr>
              <td style="vertical-align:middle;padding-right:10px;">
                <img src="$logo" width="34" height="34" alt="Ultra - Web Crawler" style="display:block;border:0;border-radius:8px;">
              </td>
              <td style="vertical-align:middle;font-size:19px;font-weight:700;letter-spacing:-0.01em;color:#14112b;">Ultra - Web Crawler</td>
            </tr>
          </table>
          $content
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:28px 0 0;border-top:1px solid #e9e6f3;">
            <tr><td style="padding-top:16px;font-size:12px;line-height:1.6;color:#6f6a86;">
              Crawl any site. Get every listing.<br>
              &copy; $year demelos LLC &middot;
              <a href="$page" style="color:#6f6a86;">demelos.com/tools/ultracrawler</a> &middot;
              <a href="mailto:$support" style="color:#6f6a86;">$support</a>
            </td></tr>
          </table>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
HTML;
}

/** A code or key, shown large and monospaced. Keys are longer, so smaller. */
function email_box(string $value, bool $long = false): string
{
    $size = $long ? 'font-size:19px;letter-spacing:0.06em;' : 'font-size:30px;letter-spacing:0.32em;';
    return '<div style="margin:24px 0 4px;padding:18px 20px;background:#fef4e8;border:1px solid #f6d9b4;border-radius:10px;'
        . "font-family:'SF Mono',Menlo,Consolas,monospace;font-weight:700;{$size}text-align:center;color:#9a5400;word-break:break-all;\">"
        . h($value) . '</div>';
}

function email_button(string $label, string $url): string
{
    return '<p style="margin:24px 0 0;text-align:center;"><a href="' . h($url) . '" style="display:inline-block;background:#f57d05;'
        . 'color:#ffffff;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:600;font-size:15px;">'
        . h($label) . '</a></p>';
}

// ---------------------------------------------------------------- the emails

function mail_license_code(string $to, string $code): void
{
    $html = email_frame(
        '<h1 style="margin:0 0 12px;font-size:22px;font-weight:700;">Your verification code</h1>'
        . '<p style="' . MAIL_P . '">Enter this code on the Ultra - Web Crawler page or in the app to verify your email:</p>'
        . email_box($code)
        . '<p style="' . MAIL_MUTED . '">This code expires in 30 minutes. Didn&rsquo;t ask for it? Ignore this email.</p>'
    );
    $text = "Your Ultra - Web Crawler verification code is $code\n\n"
        . "Enter it on the Ultra - Web Crawler page or in the app to verify your email. It expires in 30 minutes.\n\n"
        . "Didn't ask for it? Ignore this email.\n";
    queue_mail($to, "$code is your Ultra - Web Crawler verification code", $text, $html);
}

function mail_license_key(string $to, string $key): void
{
    $macs = LICENSE_MAX_ACTIVATIONS;
    $html = email_frame(
        '<h1 style="margin:0 0 12px;font-size:22px;font-weight:700;">Your free Ultra - Web Crawler license</h1>'
        . '<p style="' . MAIL_P . '">Your email is verified. Ultra - Web Crawler asks for this key the first time it opens:</p>'
        . email_box($key, true)
        . "<p style=\"" . MAIL_MUTED . "\">One license covers up to $macs Macs.</p>"
        . email_button('Download Ultra - Web Crawler', ULTRACRAWLER_PAGE)
        . '<p style="' . MAIL_MUTED . '">Keep this email. Lost the key? Verify your email again on the Ultra - Web Crawler page and we&rsquo;ll send the same one.</p>'
    );
    $text = "Your email is verified. Your free Ultra - Web Crawler license key:\n\n"
        . "    $key\n\n"
        . "Ultra - Web Crawler asks for it the first time it opens. One license covers up to $macs Macs.\n\n"
        . "Download Ultra - Web Crawler: " . ULTRACRAWLER_PAGE . "\n\n"
        . "Keep this email. Lost the key? Verify your email again on the Ultra - Web Crawler page and we'll send the same one.\n";
    queue_mail($to, 'Your Ultra - Web Crawler license key', $text, $html);
}
