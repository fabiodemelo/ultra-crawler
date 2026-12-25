#!/usr/bin/env python3
"""End-to-end test of the Ultra Crawler license API (docs/license-api.md).

    python3 server/tests/license_test.py

Runs against the live server. It reads TEST_SECRET over ssh, issues real
Ultra Crawler licenses for throwaway ultracrawler-test+<random>@demelos.com
addresses (order_ref ultracrawler-api-test, never emailed) and deletes them from
the license server at the end. Adapted from cloudUP/server/tests/license_test.py.
"""
import json
import re
import secrets
import subprocess
import sys
import threading
import urllib.error
import urllib.request

BASE = "https://www.demelos.com/tools/ultracrawler/api/v1/"
SSH = ["ssh", "-o", "RemoteCommand=none", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "demelos"]
ENV_FILE = "/home/demelos.com/ultracrawler-api.env"
ADMIN_ENV = "/home/demelos.com/admin-portal/backend/.env"
UA = "UltraCrawler-Test/1"
KEY_RE = re.compile(r"^DM(-[0-9A-Z]{4}){6}$")
TEST_SECRET = ""
PASSED = 0


def test_email():
    return "ultracrawler-test+%s@demelos.com" % secrets.token_hex(6)


def ssh(cmd):
    out = subprocess.run(SSH + [cmd], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError("ssh command failed: %s" % out.stderr.strip()[-300:])
    return out.stdout


def code_rows(email):
    # Test emails are [a-z0-9+@.] only, so they are safe inside the query.
    q = "SELECT COUNT(*) FROM license_codes WHERE email='%s'" % email
    return ssh("sudo -n mysql -N -B ultracrawler -e %s" % json.dumps(q)).strip()


def call(method, path, body=None, test=False):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if test:
        req.add_header("X-UltraCrawler-Test", TEST_SECRET)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    parsed = None
    if raw:
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw.decode(errors="replace")[:200]
    return status, parsed


def check(cond, what, detail=None):
    global PASSED
    if not cond:
        raise AssertionError("FAIL: %s %s" % (what, "" if detail is None else "-> %r" % (detail,)))
    PASSED += 1
    print("  ok  %s" % what)


def expect(resp, status, what):
    check(resp[0] == status, "%s (HTTP %d)" % (what, status), resp)
    return resp[1]


def clear_limits(*emails):
    st, body = call("POST", "test/reset-limits", {"emails": list(emails)}, test=True)
    if st != 204:
        raise RuntimeError("could not clear rate limits: %r %r" % (st, body))


def start(email, test=True):
    return call("POST", "license/start", {"email": email}, test=test)


def finish(email, code):
    return call("POST", "license/finish", {"email": email, "code": code})


def wrong(code):
    return "%06d" % ((int(code) + 1) % 1000000)


def run(created):
    a, b, d = test_email(), test_email(), test_email()
    created += [a, b, d]
    clear_limits(a, b, d)

    print("routing")
    expect(call("GET", "license/start"), 405, "GET on a POST route")
    expect(call("POST", "nope"), 404, "unknown path")
    expect(call("POST", "lib/core.php"), 404, "lib/ is not reachable")
    expect(call("POST", "test/reset-limits", {"emails": []}), 404, "test route hidden without the header")

    print("license/start")
    expect(start("not-an-email"), 400, "bad email rejected")
    expect(call("POST", "license/start", {}), 400, "missing email rejected")
    st, body = start(d, test=False)
    check(st == 202 and "test_code" not in body, "no code in the reply without the test header", (st, body))
    code = expect(start(a.upper()), 202, "start, other case, test header")["test_code"]
    check(re.fullmatch(r"[0-9]{6}", code) is not None, "six-digit code", code)
    check(code_rows(a) == "1", "one live code per email", code_rows(a))
    again = expect(start(a), 202, "start again within a minute")
    check("test_code" not in again, "a code under a minute old isn't replaced", again)

    print("license/finish")
    e = expect(finish(a, wrong(code)), 401, "wrong code refused")
    check(e["error"] == "bad_code", "error is bad_code", e)
    expect(finish(a, "12ab56"), 400, "malformed code rejected")
    lic = expect(finish(a, code), 200, "right code gives a license")
    key = lic["license_key"]
    check(KEY_RE.match(key) is not None, "license key format DM-XXXX-...", key)
    check(lic["email"] == a and lic["max_activations"] == 5, "reply names email and 5 Macs", lic)
    expect(finish(a, code), 401, "a used code can't be reused")
    check(code_rows(a) == "0", "code row deleted after use", code_rows(a))

    code2 = expect(start(a), 202, "start again for the same email")["test_code"]
    again = expect(finish(a, code2), 200, "verify again")
    check(again["license_key"] == key, "same email gets the same key back", (key, again))

    print("attempt limit")
    code3 = expect(start(b), 202, "start for a second email")["test_code"]
    for i in range(5):
        expect(finish(b, wrong(code3)), 401, "wrong guess %d/5" % (i + 1))
    expect(finish(b, code3), 401, "right code dead after 5 wrong guesses")
    clear_limits(a, b)
    code4 = expect(start(b), 202, "a new code works again")["test_code"]
    other = expect(finish(b, code4), 200, "second email gets a license")
    check(other["license_key"] != key, "different emails get different keys", other)

    print("concurrent finishes")
    e = test_email()
    created.append(e)
    code5 = expect(start(e), 202, "start for a new email")["test_code"]
    out = []
    ths = [threading.Thread(target=lambda: out.append(finish(e, code5))) for _ in range(2)]
    [th.start() for th in ths]
    [th.join() for th in ths]
    keys = {r[1]["license_key"] for r in out if r[0] == 200}
    check(len(keys) == 1, "two finishes at once give one key", out)

    print("rate limit")
    clear_limits(*created)
    for i in range(5):
        expect(start(a), 202, "start %d/5" % (i + 1))
    st, e = start(a)
    check(st == 429 and 3000 < e["retry_after"] <= 3600, "6th start in an hour is 429", (st, e))


def delete_live_licenses(created):
    db = ssh("sudo -n sed -n 's/^DB_NAME=//p' %s" % ADMIN_ENV).strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+", db):
        print("cleanup: could not read the license database name; delete test licenses by hand")
        return
    emails = ",".join("'%s'" % e for e in created)
    where = "customer_email IN (%s) AND order_ref='ultracrawler-api-test'" % emails
    ssh("sudo -n mysql %s -e %s" % (db, json.dumps(
        "DELETE a FROM dmadmin_license_activations a JOIN dmadmin_licenses l ON l.id=a.license_id WHERE l.%s;"
        " DELETE FROM dmadmin_licenses WHERE %s" % (where, where))))
    left = ssh("sudo -n mysql -N -B %s -e %s" % (db, json.dumps(
        "SELECT COUNT(*) FROM dmadmin_licenses WHERE %s" % where))).strip()
    print("cleanup: %s test licenses left on the license server" % left)


def main():
    global TEST_SECRET
    TEST_SECRET = ssh("sudo -n sed -n 's/^TEST_SECRET=//p' %s" % ENV_FILE).strip()
    if len(TEST_SECRET) < 32:
        sys.exit("TEST_SECRET is not set; test mode is off.")
    created = []
    ok = False
    try:
        run(created)
        ok = True
    except AssertionError as e:
        print(e)
    finally:
        if created:
            clear_limits(*created)
            delete_live_licenses(created)
    print("%s: %d checks passed" % ("PASS" if ok else "FAIL", PASSED))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
