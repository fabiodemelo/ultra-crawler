# Packaging & Signing (memory for future sessions)

## Build a release DMG

```sh
sh scripts/build_dmg.sh              # build + sign (+ notarize if ASC_ISSUER set)
```

- Version comes from `pyproject.toml`. Output: `dist/Ultra-Web-Crawler-<version>.dmg`.
- DMGs are >100MB so they go to **GitHub Releases**, not the git tree
  (`.gitignore` excludes `dist/*`; force-add only if ever needed).
- Release command pattern:
  `gh release create v<version> dist/Ultra-Web-Crawler-<version>.dmg --title "Ultra Web Crawler v<version>" --notes "..."`

## Credentials (as of 2026-12-24)

| Item | Value |
|---|---|
| Signing identity | `Developer ID Application: Fabio DeMelo (8V6DT796JV)` |
| Team ID | `8V6DT796JV` |
| Bundle identifier | `com.demelos.ultra-crawler` |
| Entitlements | `packaging/entitlements.plist` (allow-jit, unsigned-exec-memory, no library validation) |
| App Store Connect API key (current) | `~/.appstoreconnect/private_keys/AuthKey_L7859JY3J8.p8` (key ID `L7859JY3J8`, generated 2026-12-24, downloaded from ~/Downloads) |
| Older keys (return 401) | `AuthKey_Z3PB956L6L.p8`, `~/github/.keys/ourkle/AuthKey_XM3R92QYH6.p8` |
| **Issuer ID** | **MISSING** — needed for notarization. Get it from App Store Connect → Users and Access → Integrations → Team Keys (UUID at top of page). All three API keys returned 401 with valid tokens; with the issuer, try `ASC_ISSUER=<uuid> sh scripts/build_dmg.sh` first, and if the key still 401s, an app-specific password (apple-id method) is the fallback. |

## Frozen-app notes

- Bundled app stores data in `~/Library/Application Support/Ultra Web Crawler`
  (see `crawler/store.py: project_root()`), so a fresh install starts with an
  empty site list — the repo's `data/` (124 sites) stays in the checkout.
- The bundled app auto-starts firecrawl-local on port 3002 (`crawler/desktop.py: _ensure_engine()`),
  overriding via `FIRECRAWL_LOCAL_BIN`.
- `REPO_IS_GIT` is false inside the bundle → the "Update Available" button hides itself.