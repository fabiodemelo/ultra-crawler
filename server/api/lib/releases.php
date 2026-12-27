<?php
// Ultra Crawler public update feed: GET releases/latest.
//
// The repo is private, so the app cannot read GitHub releases unauthenticated.
// The newest DMG in the public web root (next to this API's parent folders)
// is the release; uploading a new DMG publishes the update automatically.
// No database or secrets involved.

declare(strict_types=1);
defined('ULTRACRAWLER_API') || exit;

function h_releases_latest(): array
{
    $root = realpath(__DIR__ . '/../../../'); // public_html/tools/ultracrawler
    if ($root === false || !is_dir($root)) {
        throw new HttpError(404, 'no_release', 'No release is published yet.');
    }
    $best = null;
    foreach (glob($root . '/Ultra-Web-Crawler-*.dmg') ?: [] as $file) {
        if (!preg_match('/^Ultra-Web-Crawler-(\d+(?:\.\d+)*)\.dmg$/', basename($file), $m)) {
            continue;
        }
        if ($best === null || version_compare($m[1], $best['version'], '>')) {
            $best = [
                'version' => $m[1],
                'tag' => 'v' . $m[1],
                'dmg_url' => 'https://www.demelos.com/tools/ultracrawler/' . basename($file),
            ];
        }
    }
    if ($best === null) {
        throw new HttpError(404, 'no_release', 'No release is published yet.');
    }
    return [200, $best];
}
