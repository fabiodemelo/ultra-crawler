# Packaging & Signing (memory for future sessions)

## Build a release DMG

```sh
sh scripts/build_dmg.sh              # build + sign + notarize + staple
```

- `build_dmg.sh` now defaults to the working key (`L7859JY3J8`) and issuer
  (`69a6de8e-…`); override with `ASC_KEY` / `ASC_ISSUER` if ever needed.
- After a successful build, always `gh release create` the DMG — the bundled
  app's self-update reads `releases/latest` (since v1.75) and needs the
  release + `.dmg` asset to exist.

- Version comes from `pyproject.toml`. Output: `dist/Ultra-Web-Crawler-<version>.dmg`.
- DMGs are >100MB so they go to **GitHub Releases**, not the git tree
  (`.gitignore` excludes `dist/*`; force-add only if ever needed).
- Release command pattern:
  `gh release create v<version> dist/Ultra-Web-Crawler-<version>.dmg --title "Ultra Web Crawler v<version>" --notes "..."`

## Self-update (bundled app, v1.75+)

- `GET /api/update/check` in a frozen build queries GitHub `releases/latest`;
  `POST /api/update/apply` downloads the DMG, `hdiutil attach`es it, swaps the
  running `.app` in place with `ditto` (rollback on failure), detaches, and
  `execv`s the new binary.
- **User data is never touched**: it lives in
  `~/Library/Application Support/Ultra Web Crawler/data` (see
  `crawler/store.py: project_root()`), outside the bundle, so every update
  and every new user install keeps its own data.

## Credentials (as of 2026-12-24)

| Item | Value |
|---|---|
| Signing identity | `Developer ID Application: Fabio DeMelo (8V6DT796JV)` |
| Team ID | `8V6DT796JV` |
| Bundle identifier | `com.demelos.ultra-crawler` |
| Entitlements | `packaging/entitlements.plist` (allow-jit, unsigned-exec-memory, no library validation) |
| App Store Connect API key (current) | `~/.appstoreconnect/private_keys/AuthKey_L7859JY3J8.p8` (key ID `L7859JY3J8`, generated 2026-12-24, downloaded from ~/Downloads) |
| Older keys (return 401) | `AuthKey_Z3PB956L6L.p8`, `~/github/.keys/ourkle/AuthKey_XM3R92QYH6.p8` |
| Issuer ID | `69a6de8e-ff89-47e3-e053-5b8c7c11a4d1` (App Store Connect → Users and Access → Integrations → Team Keys). Notarization WORKS with key `L7859JY3J8` + this issuer (v1.74 first notarized build, 2026-12-24). Note: the ASC REST API still 401s with this key even though notarytool accepts it — ignore that, notarytool is all we need. |

## Frozen-app notes

- Bundled app stores data in `~/Library/Application Support/Ultra Web Crawler`
  (see `crawler/store.py: project_root()`), so a fresh install starts with an
  empty site list — the repo's `data/` (124 sites) stays in the checkout.
- The bundled app auto-starts firecrawl-local on port 3002 (`crawler/desktop.py: _ensure_engine()`),
  overriding via `FIRECRAWL_LOCAL_BIN`.
- `REPO_IS_GIT` is false inside the bundle → the "Update Available" button hides itself.