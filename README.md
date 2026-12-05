# Paste Downloader

A Windows GUI tool that decrypts [PrivateBin](https://privatebin.info/) pastes, extracts download links, and downloads all files with progress tracking.

![Python](https://img.shields.io/badge/Python-3.9%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)

## Features

- **PrivateBin v2 decryption** — AES-256-GCM with PBKDF2-SHA256 key derivation
- **Automatic link extraction** — finds all download URLs in the decrypted paste
- **fuckingfast.co support** — resolves page URLs to direct download links via HTMX
- **Resumable downloads** — data goes to a `.part` file; Stop, a failed attempt, or closing the app keeps it, and the next run asks the server only for the missing bytes (HTTP Range)
- **Safe file handling** — files get their final name only once complete; existing files are skipped
- **Progress UI** — per-file percentage, speed and ETA, with a smooth overall progress bar
- **Retry logic** — configurable retries with exponential backoff
- **Filename detection** — from Content-Disposition headers, URL paths, or fragments

## Screenshot

The app provides a simple tkinter GUI where you paste a PrivateBin URL, choose a download folder, and click to fetch and download all files.

## Quick Start

### Option 1: Download the exe (no Python needed)

1. Go to [Releases](../../releases/latest)
2. Download `Paste.Downloader.exe`
3. Run it

### Option 2: Run from source

```bash
# Clone the repo
git clone https://github.com/iamhelitha/paste-downloader.git
cd paste-downloader

# Install dependencies
pip install -r requirements.txt

# Run
python paste_downloader.py
```

Or just double-click `run.bat` on Windows.

### Option 3: Build the exe yourself

Double-click `build.bat` or run:

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --noconsole --name "Paste Downloader" paste_downloader.py
```

The exe will be in the `dist/` folder.

## Usage

1. Paste a PrivateBin URL (e.g. `https://paste.example.com/?abc123#SecretKey`)
2. Choose a download folder
3. Click **Fetch Links** to decrypt the paste and list all download URLs
4. Click **Download All** to start downloading
5. Click **Stop** at any time — clicking **Download All** again resumes where it left off

## Dependencies

| Package | Purpose |
|---------|---------|
| `requests` | HTTP requests |
| `cryptography` | AES-256-GCM decryption |
| `curl_cffi` | Browser TLS fingerprint impersonation (bypasses Cloudflare) |

`curl_cffi` is optional but recommended — without it, some download hosts (e.g. fuckingfast.co) may return 403 errors due to Cloudflare bot detection.

## How It Works

1. **Paste decryption**: Fetches the paste via the PrivateBin API, derives the AES key from the base58-encoded fragment using PBKDF2-SHA256, and decrypts with AES-256-GCM
2. **Link extraction**: Finds all HTTP/HTTPS URLs in the decrypted text
3. **URL resolution**: For hosts like fuckingfast.co, resolves page URLs to direct CDN download links using the site's HTMX endpoint
4. **Download**: Streams each file with progress tracking, writing to `.part` files and renaming on completion; an existing `.part` file is resumed with an HTTP `Range` request

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

Pushing a `v*` tag runs the tests, builds the exe and publishes it as a **pre-release**; promote it to a full release on GitHub after testing.

## License

MIT
