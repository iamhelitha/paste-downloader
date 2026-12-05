# Changelog

Each release's notes on GitHub are taken from its section below, so add a
section here before pushing a new `v*` tag.

## v1.1.0

### New
- **Resumable downloads** — Stop, a failed attempt or closing the app now keeps the `.part` file, and the next run asks the server only for the missing bytes instead of starting over. If the server doesn't support resuming, the file restarts from zero.
- **Speed and ETA** shown for each file, and the progress bar now moves during each file instead of only after it finishes.
- **Close confirmation** — closing the window during a download asks first.

### Fixes
- Builds made with `build.bat` (and `run.bat`) now include `curl_cffi`, so fuckingfast.co links no longer fail with 403 errors there.
- Fixed a crash at startup on Python 3.9 (and 3.8).
- `www.fuckingfast.co` links are now resolved like `fuckingfast.co` ones.

### Development
- Added a test suite (`python -m pytest`); the release build now runs it on Python 3.9 and 3.13 first.
- Releases are published as pre-releases until tested.

## v1.0.0

First release.

- Decrypts PrivateBin v2 pastes (AES-256-GCM, PBKDF2-SHA256) from the full paste link
- Extracts and de-duplicates all download links in the paste
- Resolves fuckingfast.co page links to direct downloads (uses `curl_cffi` to get past Cloudflare)
- Downloads every file to the chosen folder, showing percentage and MB downloaded
- Retries failed downloads up to 3 times with back-off
- Skips files that already exist; unfinished files are written as `.part` and only renamed once complete
- Picks file names from the server's Content-Disposition header or the link itself
- Stop button to cancel downloads
