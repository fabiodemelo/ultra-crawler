"""Builds toolsassets/ultracrawler/index.html from the shared demelos header and styles.

Usage:
  python3 website/build_page.py website/parts.json out/index.html
"""
import json
import os
import sys

parts = json.load(open(sys.argv[1]))  # header, css and burger script from the CloudUp page
out = sys.argv[2]
DMG = "Ultra-Web-Crawler-1.83.dmg"
V = "183"

css_extra = """
:root { --accent:#f57d05; --accent2:#ffab5e; }
.btn:hover, .topbar-links a.btn-sm:hover { background:#d96b04; }
.hero { background:radial-gradient(55% 60% at 78% 40%, rgba(245,125,5,.22), transparent 70%), radial-gradient(40% 50% at 10% 0%, rgba(255,171,94,.10), transparent 70%); }
h1 .grad { background:linear-gradient(90deg,#ffab5e 0%,#f57d05 55%,#ffd9ae 100%); -webkit-background-clip:text; background-clip:text; color:transparent; }
.eyebrow { background:rgba(245,125,5,.14); border-color:rgba(245,125,5,.35); }
.brand img { width:36px; border-radius:9px; }
.note { background:var(--panel); border:1px solid var(--border); border-left:3px solid var(--accent); border-radius:10px; padding:16px 18px; color:var(--muted); font-size:.95rem; }
.note strong { color:var(--text); }
.shots { display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:16px; margin-top:16px; }
.shot img { width:100%; border-radius:14px; border:1px solid var(--border); cursor:zoom-in; }
.shot .cap { color:var(--muted); font-size:.85rem; margin-top:6px; }
.hero-shot img { width:100%; border-radius:16px; border:1px solid var(--border); cursor:zoom-in; }
@media(max-width:900px){ .hero-grid { grid-template-columns:1fr !important; } }
/* Free license gate: email, emailed code, then the download. */
.gate { width:100%; max-width:520px; background:var(--panel); border:1px solid var(--border); border-radius:14px; padding:20px; }
.gate h2 { font-size:1.1rem; margin-bottom:4px; }
.gate p { color:var(--muted); font-size:.92rem; }
.gate form { display:flex; flex-wrap:wrap; gap:10px; margin-top:14px; }
.gate label { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
.gate input { flex:1 1 220px; min-width:0; background:#0e0e18; border:1px solid var(--border); color:var(--text); border-radius:10px; padding:13px 14px; font-size:1rem; font-family:inherit; }
.gate input:focus { outline:2px solid var(--accent); outline-offset:1px; border-color:var(--accent); }
.gate input.code { letter-spacing:.35em; font-variant-numeric:tabular-nums; max-width:220px; }
.gate button { background:var(--accent); color:#fff; border:0; border-radius:10px; padding:13px 22px; font-size:1rem; font-weight:600; font-family:inherit; cursor:pointer; }
.gate button:hover { background:#d96b04; }
.gate button:disabled { opacity:.6; cursor:progress; }
.gate .link { background:none; color:var(--accent2); padding:0; font-size:.9rem; font-weight:500; text-decoration:underline; }
.gate .link:hover { background:none; color:var(--text); }
.gate .row { display:flex; flex-wrap:wrap; gap:16px; margin-top:12px; }
.gate .err { color:#ff8a8a; font-size:.9rem; margin-top:10px; min-height:1.2em; }
.gate .key { display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin:14px 0; }
.gate .key code { flex:1 1 260px; background:#0e0e18; border:1px solid var(--border); border-radius:10px; padding:12px 14px; font-size:1rem; letter-spacing:.04em; color:var(--accent2); word-break:break-all; }
.gate .key button { padding:11px 16px; font-size:.92rem; background:transparent; border:1px solid var(--border); color:var(--text); }
.gate .btn { margin-top:4px; }
@media(max-width:600px){ .gate .btn { width:100%; text-align:center; } }
[hidden] { display:none !important; }
"""

kinds = [
    ("Real estate", "Homes, assumables, foreclosures"),
    ("RFPs & bids", "SAM.gov, PublicPurchase"),
    ("Auctions", "GSA Auctions, GovDeals"),
    ("Job boards", "Openings, postings"),
    ("Events", "Meetups, calendars"),
    ("Anything else", "Add your own URL"),
]
kinds_html = "\n".join(f'    <div class="provider">{n}<span>{c}</span></div>' for n, c in kinds)

ld = {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    "name": "Ultra - Web Crawler",
    "url": "https://www.demelos.com/tools/ultracrawler/",
    "description": "A desktop web crawler for listings. Group your sites, scan them in one click, and collect every listing past robots.txt, CAPTCHAs and paywalls.",
    "applicationCategory": "UtilitiesApplication",
    "operatingSystem": "macOS 13 Ventura or newer (Apple Silicon, arm64)",
    "softwareVersion": "1.76",
    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
    "publisher": {"@type": "Organization", "name": "demelos LLC", "url": "https://www.demelos.com"},
    "image": "https://www.demelos.com/tools/ultracrawler/shots/home.jpg",
}

page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Ultra - Web Crawler: crawl any site, get every listing</title>
<meta name="description" content="A desktop web crawler for listings. Group your sites, scan them in one click, and collect every listing past robots.txt, CAPTCHAs and paywalls. Free license by email for macOS.">
<meta name="keywords" content="web crawler macOS, listing scraper, real estate listings crawler, RFP crawler, Zillow crawler, Ultra Web Crawler">
<link rel="canonical" href="https://www.demelos.com/tools/ultracrawler/">
<meta property="og:title" content="Ultra - Web Crawler: crawl any site, get every listing">
<meta property="og:description" content="Group your sites, scan them in one click and collect every listing past robots.txt, CAPTCHAs and paywalls.">
<meta property="og:type" content="website">
<meta property="og:url" content="https://www.demelos.com/tools/ultracrawler/">
<meta property="og:image" content="https://www.demelos.com/tools/ultracrawler/shots/home.jpg?v={V}">
<link rel="icon" type="image/png" href="mark.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
{parts['css']}{css_extra}</style>
<script type="application/ld+json">{json.dumps(ld)}</script>
</head>
<body>
{parts['header']}<nav class="topbar">
  <div class="wrap-wide topbar-in">
    <a class="brand" href="#top" aria-label="Ultra Web Crawler home"><img src="mark.png" alt="Ultra Web Crawler icon" width="36" height="36"><span>Ultra<b>Crawler</b></span></a>
    <div class="topbar-links">
      <a href="#kinds">What it crawls</a>
      <a href="#start">Get started</a>
      <a class="btn-sm" href="#download">Download</a>
    </div>
  </div>
</nav>

<header class="hero" id="top">
  <div class="wrap-wide hero-grid">
    <div class="hero-copy">
      <p class="eyebrow"><span class="dot"></span>Free license by email · macOS · Signed &amp; notarized</p>
      <h1>Crawl any site.<br><span class="grad">Get every listing.</span></h1>
      <p class="tagline">Ultra - Web Crawler watches the sites you care about — Zillow, SAM.gov, GSA Auctions, your own portal — scans them in one click and pulls the listings into one clean place. Bypass mode walks past robots.txt, CAPTCHAs and warnings like a real browser.</p>
      <div class="gate" id="download">
        <div id="gate-email">
          <h2>Get Ultra - Web Crawler</h2>
          <p>Enter your email and we'll send a 6-digit code. Verify it to get your free license and the download.</p>
          <form id="email-form" novalidate>
            <label for="gate-email-input">Email</label>
            <input id="gate-email-input" type="email" name="email" autocomplete="email" placeholder="you@example.com" required maxlength="254">
            <button type="submit">Email me a code</button>
          </form>
        </div>
        <div id="gate-code" hidden>
          <h2>Check your email</h2>
          <p>We sent a 6-digit code to <strong id="gate-sent-to"></strong>. It expires in 30 minutes.</p>
          <form id="code-form" novalidate>
            <label for="gate-code-input">6-digit code</label>
            <input id="gate-code-input" class="code" type="text" name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{{6}}" maxlength="6" placeholder="000000" required>
            <button type="submit">Verify</button>
          </form>
          <div class="row">
            <button type="button" class="link" id="gate-resend">Send a new code</button>
            <button type="button" class="link" id="gate-change">Use a different email</button>
          </div>
        </div>
        <div id="gate-done" hidden>
          <h2>Your free license</h2>
          <p>We also emailed it to <strong id="gate-done-to"></strong>. Ultra - Web Crawler asks for it the first time it opens. One license covers up to 5 Macs.</p>
          <div class="key"><code id="gate-key"></code><button type="button" id="gate-copy">Copy</button></div>
          <a class="btn" id="gate-download" href="{DMG}">Download for Mac</a>
          <div class="row"><button type="button" class="link" id="gate-reset">Use a different email</button></div>
        </div>
        <p class="err" id="gate-error" role="alert" aria-live="polite"></p>
      </div>
      <p class="fine">Version 1.76 · Free license by email. We use your email for your license and nothing else.</p>
    </div>
    <div class="hero-shot">
      <img src="shots/home.jpg?v={V}" alt="Ultra - Web Crawler on a Mac showing site groups in a sidebar, colored scan status per site and crawled listing cards" width="1600" height="1050">
    </div>
  </div>
</header>

<section class="wrap">
  <h2>Built to finish the crawl</h2>
  <div class="feature-grid">
    <div class="card"><h3>Group your sites, scan in one click</h3><p>Put Zillow, foreclosure sites or RFP boards into groups, then press the play button on a group and every site gets scanned in sequence with friendly pause timing between pages.</p></div>
    <div class="card"><h3>Bypass mode</h3><p>When a site throws robots.txt, a CAPTCHA or a cookie wall, bypass mode takes over with a real browser and keeps going. The crawl finishes instead of stopping at the first warning.</p></div>
    <div class="card"><h3>Status at a glance</h3><p>Green means listings came back. Orange means the site crawled but no listings were found. Red means blocked. Filter by color, search, and jump to the errors page to clear what failed.</p></div>
    <div class="card"><h3>Listings, not just pages</h3><p>Each site type knows what a listing looks like — homes, opportunities, auctions — so results arrive as listing cards with photos, links and details instead of raw HTML.</p></div>
    <div class="card"><h3>Exports and your own database</h3><p>Export results as JSON or CSV, or push them into your own site's database through its API. Per-site crawl limits and pause settings keep big portals happy.</p></div>
    <div class="card"><h3>Updates that keep your data</h3><p>The app checks GitHub for new versions, installs them in place and restarts. Your sites, groups and crawl history survive every update.</p></div>
  </div>
</section>

<section class="wrap" id="kinds">
  <h2>What it crawls</h2>
  <div class="provider-grid">
{kinds_html}
  </div>
  <p style="color:var(--muted);font-size:.9rem;margin-top:14px">Add any URL as a site of your own. Fresh installs come ready to test with a Zillow example and proven sources like SAM.gov and GSA Auctions.</p>
</section>

<section class="wrap">
  <div class="note"><strong>See it working.</strong> Press play on the Zillow group in the screenshot and the crawler walks the homes pages, opens each listing and fills the panel. Blocked or slow sites keep their own settings, so one stubborn site never stops the rest.</div>
</section>

<section class="wrap">
  <h2>See it in action</h2>
  <div class="shots">
    <div class="shot"><img src="shots/home.jpg?v={V}" alt="The Ultra - Web Crawler main window with site groups and listing results"><div class="cap">Your sites, grouped, with scan status and results.</div></div>
    <div class="shot"><img src="shots/license.jpg?v={V}" alt="The license gate asking for the emailed license key"><div class="cap">Free license by email, typed once.</div></div>
  </div>
</section>

<section class="wrap" id="start">
  <h2>Getting started</h2>
  <ol class="steps">
    <li><h3>Get your free license and download</h3><p>Enter your email <a href="#download" style="color:var(--accent2)">above</a>, type the code we send you, then download the DMG and drag Ultra - Web Crawler into Applications. Signed and notarized by Apple, so it opens like any other Mac app.</p></li>
    <li><h3>Paste your license key</h3><p>The first time the app opens it asks for the license key from your email. Paste it once — it stays on your Mac, and works offline after activation.</p></li>
    <li><h3>Add sites and press play</h3><p>Add your own URLs, organize them into groups, and press the play button on a group to scan everything. Watch colors turn green as listings come back.</p></li>
  </ol>
</section>

<section class="wrap">
  <h2>System requirements</h2>
  <table>
    <tr><th>OS</th><td>macOS 13 Ventura or newer, Apple Silicon (arm64). Tested on macOS 26.</td></tr>
    <tr><th>Disk</th><td>About 300 MB for the app, including its local crawl engine.</td></tr>
    <tr><th>License</th><td>Free, by email. Up to 5 Macs per license.</td></tr>
    <tr><th>Price</th><td>Free</td></tr>
  </table>
</section>

<footer class="wrap">
  <p>Ultra - Web Crawler · Powered by <a href="https://www.demelos.com" style="color:var(--accent2)">demelos LLC</a></p>
</footer>
<script>
{parts['burger']}// Free license gate: license/start emails a code, license/finish returns the key.
(function () {{
  var API = '/tools/ultracrawler/api/v1/license/';
  var STORE = 'ultracrawler-license';
  var $ = function (id) {{ return document.getElementById(id); }};
  var steps = {{ email: $('gate-email'), code: $('gate-code'), done: $('gate-done') }};
  var errBox = $('gate-error');
  var email = '';

  function show(step) {{
    Object.keys(steps).forEach(function (k) {{ steps[k].hidden = k !== step; }});
    errBox.textContent = '';
  }}
  function remember(v) {{
    try {{ v ? localStorage.setItem(STORE, JSON.stringify(v)) : localStorage.removeItem(STORE); }} catch (e) {{}}
  }}
  function recall() {{
    try {{ return JSON.parse(localStorage.getItem(STORE) || 'null'); }} catch (e) {{ return null; }}
  }}
  function done(v) {{
    $('gate-key').textContent = v.license_key;
    $('gate-done-to').textContent = v.email;
    show('done');
  }}
  function message(status, body) {{
    if (status === 429) {{
      var mins = Math.max(1, Math.ceil(((body && body.retry_after) || 60) / 60));
      return 'Too many tries. Wait about ' + mins + ' minute' + (mins === 1 ? '' : 's') + ' and try again.';
    }}
    if (body && body.error === 'invalid_request') return 'Check the email address and try again.';
    return (body && body.message) || 'Something went wrong. Try again in a minute.';
  }}
  function post(path, data, button) {{
    button.disabled = true;
    errBox.textContent = '';
    return fetch(API + path, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json', 'Accept': 'application/json' }},
      body: JSON.stringify(data)
    }}).then(function (r) {{
      return r.json().catch(function () {{ return null; }}).then(function (b) {{
        if (!r.ok) throw new Error(message(r.status, b));
        return b;
      }});
    }}, function () {{
      throw new Error('No connection. Check your internet and try again.');
    }}).finally(function () {{ button.disabled = false; }});
  }}
  function sendCode(button) {{
    return post('start', {{ email: email }}, button).then(function () {{
      $('gate-sent-to').textContent = email;
      $('gate-code-input').value = '';
      show('code');
      $('gate-code-input').focus();
    }});
  }}
  function fail(e) {{ errBox.textContent = e.message; }}

  $('email-form').addEventListener('submit', function (ev) {{
    ev.preventDefault();
    var input = $('gate-email-input');
    email = input.value.trim().toLowerCase();
    if (!input.checkValidity() || !email) {{ errBox.textContent = 'Enter a valid email address.'; input.focus(); return; }}
    sendCode(ev.submitter || this.querySelector('button')).catch(fail);
  }});
  $('code-form').addEventListener('submit', function (ev) {{
    ev.preventDefault();
    var code = $('gate-code-input').value.replace(/\D/g, '');
    if (code.length !== 6) {{ errBox.textContent = 'Enter the 6-digit code from the email.'; return; }}
    post('finish', {{ email: email, code: code }}, ev.submitter || this.querySelector('button')).then(function (b) {{
      var v = {{ email: b.email, license_key: b.license_key }};
      remember(v);
      done(v);
    }}).catch(fail);
  }});
  $('gate-resend').addEventListener('click', function () {{ sendCode(this).catch(fail); }});
  $('gate-change').addEventListener('click', function () {{ show('email'); $('gate-email-input').focus(); }});
  $('gate-reset').addEventListener('click', function () {{ remember(null); show('email'); $('gate-email-input').focus(); }});
  $('gate-copy').addEventListener('click', function () {{
    var btn = this, key = $('gate-key').textContent;
    var ok = function () {{ btn.textContent = 'Copied'; setTimeout(function () {{ btn.textContent = 'Copy'; }}, 1600); }};
    if (navigator.clipboard) navigator.clipboard.writeText(key).then(ok, function () {{}});
  }});

  var saved = recall();
  if (saved && saved.license_key && saved.email) done(saved);
}})();
// Click a screenshot to view it full size.
document.querySelectorAll('.shot img, .hero-shot img').forEach(function (img) {{
  img.addEventListener('click', function () {{ window.open(img.src, '_blank'); }});
}});
</script>
</body>
</html>
"""
# GlobalUX tag and the demelos.com cookie banner, copied from the live site (it runs outside WordPress).
tracking = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracking")
for snippet, mark in (("head", "</head>"), ("footer", "</footer>"), ("body-end", "</body>")):
    if page.count(mark) != 1:
        raise SystemExit(f"expected one {mark} in the page")
    with open(os.path.join(tracking, f"{snippet}.html")) as f:
        page = page.replace(mark, f.read() + mark)

open(out, "w").write(page)
print("wrote", out, len(page))