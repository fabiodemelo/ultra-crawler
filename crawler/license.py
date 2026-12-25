"""Free license for Ultra - Web Crawler, required before use.

Ported from mobileSpace's src/main/license.ts + src/shared/license.ts; the
whole contract lives in mobileSpace's docs/license-api.md.

Getting a key: license/start emails a code and license/finish returns the
email's key (the Ultra Crawler API on demelos.com); the website does the same
before the download. Checking it: the demelos license server answers
license/v1/validate with a payload signed by its Ed25519 key, embedded here.
A Mac counts as one activation (fingerprint below).

data/license.json keeps the key and the last signed "valid" answer, so the
app and the sites it crawls keep working offline until next_check_before plus
the server's grace period.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

VALIDATE_URL = "https://www.demelos.com/admin/api/license/v1/validate"
API_BASE = "https://www.demelos.com/tools/ultracrawler/api/v1/"
LICENSE_PAGE = "https://www.demelos.com/tools/ultracrawler/"
LICENSE_PRODUCT = "dm-ultracrawler"  # dmadmin product key_slug
LICENSE_MAX_ACTIVATIONS = 5
CLOCK_SLACK_S = 86_400
DEFAULT_GRACE_S = 5 * 86_400
DEFAULT_RECHECK_S = 15 * 86_400
WEEKLY_S = 7 * 86_400  # re-validate with the server weekly while the app runs

# The license server's signing key (GET /admin/api/license/v1/pubkey), and its id.
PUBLIC_KEY_B64 = "sYSd4nI9d+Xn8dEc0fuX3uxWa6n2W2KiV7mwG6asra8="
KEY_ID = "dm-4ee864c1de46"

LICENSE_FILE = "license.json"
DEVICE_ID_FILE = "license-device-id"
CHECK_TIMEOUT_S = 10.0

OFFLINE_MESSAGE = (
    "Ultra - Web Crawler couldn't reach demelos.com to check your license. "
    "Connect to the internet and try again."
)

_FINGERPRINT: str | None = None


# ------------------------------------------------------------------ pure helpers


def parse_payload(text: str) -> dict[str, Any] | None:
    """Parse the payload text the signature covers; None if it isn't one."""
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(raw, dict) or raw.get("v") != 1:
        return None
    for key in ("status", "product", "fingerprint", "nonce"):
        if not isinstance(raw.get(key), str):
            return None
    if not isinstance(raw.get("issued_at"), (int, float)) or isinstance(raw.get("issued_at"), bool):
        return None
    license_key = raw.get("license_key")
    if license_key is not None and not isinstance(license_key, str):
        return None
    for key in ("expires_at", "next_check_before", "grace_seconds", "max_activations"):
        value = raw.get(key)
        if value is not None and not isinstance(value, (int, float)):
            return None
    raw["license_key"] = license_key or ""
    return raw


def freshness(payload: dict[str, Any], key: str, fingerprint: str, now: int) -> str:
    """How a saved 'valid' answer stands: fresh, stale, or dead."""
    matches = (
        payload.get("status") == "valid"
        and payload.get("product") == LICENSE_PRODUCT
        and payload.get("license_key") == key
        and str(payload.get("fingerprint", "")).lower() == fingerprint.lower()
    )
    if not matches:
        return "dead"
    issued = int(payload.get("issued_at") or 0)
    if issued > now + CLOCK_SLACK_S:
        return "dead"
    expires = payload.get("expires_at")
    if expires is not None and int(expires) <= now:
        return "dead"
    recheck = int(payload.get("next_check_before") or issued + DEFAULT_RECHECK_S)
    grace = max(0, int(payload.get("grace_seconds") or DEFAULT_GRACE_S))
    if now < recheck:
        return "fresh"
    return "stale" if now < recheck + grace else "dead"


def refusal(payload: dict[str, Any]) -> str:
    """The message for a key the server refused."""
    status = payload.get("status")
    if status == "not_found":
        return "That license key wasn't found. Check it, or get yours with your email address."
    if status == "product_mismatch":
        return "That key is for a different demelos product, not Ultra - Web Crawler."
    if status in ("revoked", "suspended"):
        return "This license is turned off. Contact info@demelos.com."
    if status == "expired":
        return "This license has expired. Get a new one with your email address."
    if status == "deactivated":
        return "This Mac was removed from the license. Contact info@demelos.com."
    if status == "activation_limit":
        limit = payload.get("max_activations") or LICENSE_MAX_ACTIVATIONS
        return (
            f"This license is already used on {limit} Macs. "
            "Contact info@demelos.com to move it to this one."
        )
    return f"The license server refused the key ({status})."


def normalize_key(text: str) -> str | None:
    """`DM-XXXX-...` in upper case without spaces, or None."""
    key = re.sub(r"\s+", "", str(text or "")).upper()
    return key if re.fullmatch(r"DM(-[0-9A-Z]{4}){6}", key) else None


def mask_key(key: str) -> str:
    """`DM-ABCD-...-WXYZ` -> `DM-ABCD-XXXX-...-WXYZ`, for display."""
    parts = key.split("-")
    if len(parts) < 3:
        return key
    last = len(parts) - 1
    return "-".join(part if i <= 1 or i == last else "••••" for i, part in enumerate(parts))


def normalize_code(text: str) -> str | None:
    """A 6-digit code from whatever was typed or pasted, or None."""
    code = re.sub(r"\D", "", str(text or ""))
    return code if len(code) == 6 else None


def normalize_email(text: str) -> str | None:
    """A plausible email address, trimmed and lower-cased, or None."""
    email = str(text or "").strip().lower()
    return email if len(email) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) else None


def api_error_message(status: int, body: Any) -> str:
    """The message for a failed call to the Ultra Crawler license API."""
    data = body if isinstance(body, dict) else {}
    if status == 429:
        retry = data.get("retry_after") if isinstance(data.get("retry_after"), (int, float)) else 60
        mins = max(1, -(-int(retry) // 60))
        return f"Too many tries. Wait about {mins} minute{'' if mins == 1 else 's'} and try again."
    if data.get("error") == "invalid_request":
        return "Check the email address and the code, then try again."
    message = data.get("message")
    if isinstance(message, str) and message:
        return message[:300]
    return f"demelos.com had a problem (error {status}). Try again later."


# ------------------------------------------------------------------ signature

_server_key = Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY_B64))


def _verify_signed(payload: str, signature: str, key_id: str) -> dict[str, Any] | None:
    """The payload, if the signature over its exact bytes is the license server's."""
    if key_id != KEY_ID:
        return None
    try:
        sig = base64.b64decode(signature.strip(), validate=True)
        if len(sig) != 64:
            return None
        _server_key.verify(sig, payload.encode("utf-8"))
    except (InvalidSignature, ValueError):
        return None
    return parse_payload(payload)


# ------------------------------------------------------------------ this Mac


def fingerprint() -> str:
    """A stable id for this Mac that doesn't reveal the hardware UUID."""
    global _FINGERPRINT
    if _FINGERPRINT is None:
        digest = hashlib.sha256(("ultracrawler-license-v1|" + _host_id()).encode("utf-8")).hexdigest()
        _FINGERPRINT = digest
    return _FINGERPRINT


def _host_id() -> str:
    try:
        out = subprocess.run(
            ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        match = re.search(r'"IOPlatformUUID"\s*=\s*"([0-9A-F-]{36})"', out, re.I)
        if match:
            return match.group(1).upper()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return _fallback_id()


def _data_dir() -> Path:
    from crawler.store import project_root

    path = project_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _fallback_id() -> str:
    """A random id kept in the data folder, when the hardware UUID isn't available."""
    path = _data_dir() / DEVICE_ID_FILE
    try:
        saved = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{32}", saved):
            return saved
    except OSError:
        pass
    value = secrets.token_hex(16)
    _write_private(path, value)
    return value


# ------------------------------------------------------------------ storage


def _write_private(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def _load() -> dict[str, Any] | None:
    path = _data_dir() / LICENSE_FILE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or not normalize_key(str(raw.get("license_key", ""))):
        return None
    return {
        "license_key": normalize_key(str(raw.get("license_key", ""))) or "",
        "email": raw.get("email") if isinstance(raw.get("email"), str) else None,
        "payload": raw.get("payload") if isinstance(raw.get("payload"), str) else "",
        "signature": raw.get("signature") if isinstance(raw.get("signature"), str) else "",
        "seen_max": raw.get("seen_max") if isinstance(raw.get("seen_max"), (int, float)) else 0,
        "last_online_check": (
            raw.get("last_online_check") if isinstance(raw.get("last_online_check"), (int, float)) else 0
        ),
    }


def _save(stored: dict[str, Any]) -> None:
    _write_private(_data_dir() / LICENSE_FILE, json.dumps(stored, indent=2))


def _forget() -> None:
    try:
        (_data_dir() / LICENSE_FILE).unlink()
    except OSError:
        pass


def _now() -> int:
    return int(time.time())


def _saved_freshness(stored: dict[str, Any]) -> str:
    if not stored.get("payload") or _now() < int(stored.get("seen_max") or 0) - CLOCK_SLACK_S:
        return "dead"
    payload = _verify_signed(stored["payload"], stored["signature"], KEY_ID)
    if not payload:
        return "dead"
    return freshness(payload, stored["license_key"], fingerprint(), _now())


# ------------------------------------------------------------------ network


def _licensed(stored: dict[str, Any]) -> dict[str, Any]:
    return {
        "state": "licensed",
        "email": stored.get("email"),
        "licenseKey": mask_key(stored["license_key"]),
    }


def _check_online(key: str) -> tuple[str, dict[str, Any] | None, str, str]:
    """Ask the license server about `key` for this Mac.

    Returns ("unreachable", ...) or ("answer", payload, raw_payload, signature).
    """
    from crawler import __version__

    nonce = secrets.token_hex(16)
    fp = fingerprint()
    try:
        response = httpx.post(
            VALIDATE_URL,
            json={
                "license_key": key,
                "product": LICENSE_PRODUCT,
                "fingerprint": fp,
                "label": f"Ultra - Web Crawler {__version__}",
                "nonce": nonce,
                "sdk": f"ultracrawler-desktop/{__version__}",
            },
            timeout=CHECK_TIMEOUT_S,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
    except httpx.HTTPError:
        return ("unreachable", None, "", "")
    if response.status_code < 200 or response.status_code >= 300:
        return ("unreachable", None, "", "")
    try:
        body = response.json()
    except ValueError:
        body = None
    data = (body or {}).get("data") if isinstance(body, dict) else None
    data = data if isinstance(data, dict) else (body if isinstance(body, dict) else {})
    raw = str(data.get("payload") or "")
    signature = str(data.get("signature") or "")
    key_id = str(data.get("key_id") or "")
    payload = _verify_signed(raw, signature, key_id)
    # The answer must be for this request: our nonce, key, Mac and product.
    for_us = (
        payload is not None
        and payload.get("nonce") == nonce
        and payload.get("license_key") == key
        and str(payload.get("fingerprint", "")).lower() == fp
        and payload.get("product") == LICENSE_PRODUCT
    )
    if not payload or not for_us:
        return ("unreachable", None, "", "")
    return ("answer", payload, raw, signature)


def _activate(key: str, email: str | None = None) -> dict[str, Any]:
    """Check `key` online and save it when valid. Raises LicenseError to show."""
    kind, payload, raw, signature = _check_online(key)
    if kind == "unreachable":
        raise LicenseError(OFFLINE_MESSAGE)
    assert payload is not None
    if payload.get("status") != "valid":
        raise LicenseError(refusal(payload))
    stored = {
        "license_key": key,
        "email": email,
        "payload": raw,
        "signature": signature,
        "seen_max": _now(),
        "last_online_check": _now(),
    }
    _save(stored)
    return _licensed(stored)


class LicenseError(Exception):
    """A license message meant to be shown to the user."""


def license_status() -> dict[str, Any]:
    """The current state, asking the server only when the saved answer is
    stale or gone. Offline while still within grace counts as licensed."""
    stored = _load()
    if not stored:
        return {"state": "unlicensed"}
    fresh = _saved_freshness(stored)
    if fresh == "fresh":
        if _now() > int(stored.get("seen_max") or 0):
            _save({**stored, "seen_max": _now()})
        return _licensed(stored)
    kind, payload, raw, signature = _check_online(stored["license_key"])
    if kind == "answer" and payload is not None and payload.get("status") == "valid":
        stored = {
            **stored,
            "payload": raw,
            "signature": signature,
            "seen_max": max(_now(), int(stored.get("seen_max") or 0)),
            "last_online_check": _now(),
        }
        _save(stored)
        return _licensed(stored)
    if kind == "answer":
        _forget()
        assert payload is not None
        return {"state": "invalid", "message": refusal(payload)}
    return _licensed(stored) if fresh == "stale" else {"state": "offline", "message": OFFLINE_MESSAGE}


def weekly_revalidate(force: bool = False) -> dict[str, Any] | None:
    """Re-check with the server once a week while the app runs.

    Returns None when no check is due (or the server couldn't be reached, so
    the saved answer stands). Otherwise the same shape license_status()
    returns — including {"state": "invalid"} once the license stops being
    active, which clears the saved key so the app asks for a new one.
    """
    stored = _load()
    if not stored:
        return None
    if not force and _now() - int(stored.get("last_online_check") or 0) < WEEKLY_S:
        return None
    kind, payload, raw, signature = _check_online(stored["license_key"])
    if kind == "unreachable":
        return None  # keep the saved answer; the next pass tries again.
    if payload is not None and payload.get("status") == "valid":
        stored = {
            **stored,
            "payload": raw,
            "signature": signature,
            "seen_max": max(_now(), int(stored.get("seen_max") or 0)),
            "last_online_check": _now(),
        }
        _save(stored)
        return _licensed(stored)
    _forget()
    assert payload is not None
    return {"state": "invalid", "message": refusal(payload)}


def licensed_offline() -> bool:
    """Licensed right now, from the saved answer alone (no network)."""
    stored = _load()
    return stored is not None and _saved_freshness(stored) != "dead"


def activate_key(text: str) -> dict[str, Any]:
    """Use a key the person pasted."""
    key = normalize_key(text)
    if not key:
        raise LicenseError("A license key looks like DM-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX.")
    return _activate(key)


def _api(path_name: str, body: dict[str, Any]) -> Any:
    """POST to the Ultra Crawler license API. Raises LicenseError to show."""
    try:
        response = httpx.post(API_BASE + path_name, json=body, timeout=CHECK_TIMEOUT_S)
    except httpx.HTTPError as exc:
        raise LicenseError("No connection to demelos.com. Check your internet connection.") from exc
    if 200 <= response.status_code < 300:
        try:
            return response.json()
        except ValueError:
            return None
    try:
        data = response.json()
    except ValueError:
        data = None
    raise LicenseError(api_error_message(response.status_code, data))


def request_code(text: str) -> None:
    """Email a 6-digit code."""
    email = normalize_email(text)
    if not email:
        raise LicenseError("Enter a valid email address.")
    _api("license/start", {"email": email})


def verify_code(email_text: str, code_text: str) -> dict[str, Any]:
    """Trade the emailed code for the email's key, then activate it here."""
    email = normalize_email(email_text)
    if not email:
        raise LicenseError("Enter a valid email address.")
    code = normalize_code(code_text)
    if not code:
        raise LicenseError("Enter the 6-digit code from the email.")
    answer = _api("license/finish", {"email": email, "code": code})
    key = normalize_key(str((answer or {}).get("license_key") or "")) if isinstance(answer, dict) else None
    if not key:
        raise LicenseError("demelos.com sent an answer this version doesn't understand.")
    return _activate(key, email)