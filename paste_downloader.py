#!/usr/bin/env python3
"""
Paste Downloader
Decrypts PrivateBin pastes, extracts download links, downloads files.
Requires:  pip install -r requirements.txt
"""

from __future__ import annotations  # `list[str]` / `X | None` on Python 3.8+

import base64
import json
import os
import re
import threading
import time
import zlib
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
MAX_RETRIES = 3

# Hosts whose paste links are page URLs, not direct downloads.
# We resolve them to a real file URL before downloading.
_RESOLVE_HOSTS = {"fuckingfast.co"}


# ── PrivateBin decryption ──────────────────────────────────────────


def _base58_decode(s: str) -> bytes:
    """Decode a base58-encoded string (Bitcoin alphabet) to raw bytes."""
    n = 0
    for ch in s:
        idx = BASE58_ALPHABET.find(ch)
        if idx < 0:
            raise ValueError(f"Invalid base58 character: {ch!r}")
        n = n * 58 + idx
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    leading_ones = len(s) - len(s.lstrip("1"))
    return b"\x00" * leading_ones + raw


def decrypt_paste(url: str) -> str:
    """
    Fetch a PrivateBin v2 paste and return decrypted plaintext.

    The URL format is  ?<paste_id>#<base58_key>
    The fragment (key) never reaches the server; we decrypt locally,
    exactly as the browser JavaScript would.
    """
    parsed = urlparse(url)
    paste_id = parsed.query
    fragment = parsed.fragment
    if not paste_id or not fragment:
        raise ValueError(
            "Bad URL — expected  ?<paste_id>#<key>  format.\n"
            "Make sure you copied the full link including the # part."
        )

    master_key = _base58_decode(fragment)

    # ── fetch encrypted payload via PrivateBin JSON API ──
    api_url = f"{parsed.scheme}://{parsed.netloc}/?{paste_id}"
    resp = requests.get(
        api_url,
        headers={**HEADERS, "X-Requested-With": "JSONHttpRequest"},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()

    status = data.get("status")
    if status != 0:
        msg = data.get("message", "unknown error")
        raise ValueError(f"PrivateBin returned status {status}: {msg}")

    if "ct" not in data or "adata" not in data:
        raise ValueError(
            "Response has no 'ct'/'adata' fields — "
            "this may be a PrivateBin v1 paste (only v2 is supported)."
        )

    # ── extract crypto parameters from adata ──
    # adata = [[iv_b64, salt_b64, iterations, key_bits, tag_bits,
    #           algo, mode, compression], format, openDiscussion, burn]
    spec = data["adata"][0]
    iv = base64.b64decode(spec[0])
    salt = base64.b64decode(spec[1])
    iterations = int(spec[2])
    key_bits = int(spec[3])
    compression = spec[7] if len(spec) > 7 else "none"

    # ── derive AES key with PBKDF2-SHA256 ──
    derived_key = PBKDF2HMAC(
        algorithm=SHA256(),
        length=key_bits // 8,
        salt=salt,
        iterations=iterations,
    ).derive(master_key)

    # ── AES-256-GCM decrypt ──
    ct_bytes = base64.b64decode(data["ct"])  # ciphertext || GCM tag
    # associated data must be the JSON-serialised adata exactly as
    # JavaScript's JSON.stringify() would produce it (no spaces)
    ad = json.dumps(data["adata"], separators=(",", ":")).encode("utf-8")
    try:
        plaintext = AESGCM(derived_key).decrypt(iv, ct_bytes, ad)
    except InvalidTag:
        raise ValueError(
            "Decryption failed — the key (# part of the URL) is wrong or "
            "incomplete, or the paste is password-protected (not supported)."
        ) from None

    if compression == "zlib":
        try:
            plaintext = zlib.decompress(plaintext)
        except zlib.error:
            # raw deflate (no zlib/gzip header) — common in PrivateBin
            plaintext = zlib.decompress(plaintext, -zlib.MAX_WBITS)

    text = plaintext.decode("utf-8")

    # PrivateBin wraps content in {"paste": "…"}
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and "paste" in obj:
            return obj["paste"]
    except (json.JSONDecodeError, TypeError):
        pass
    return text


# ── link helpers ───────────────────────────────────────────────────


def extract_links(text: str, exclude_host: str = "") -> list[str]:
    """
    Pull every URL from decrypted paste text, deduplicated.
    Links back to the paste host itself are skipped.
    """
    raw = re.findall(r"https?://\S+", text)
    seen: set[str] = set()
    out: list[str] = []
    for u in raw:
        u = u.rstrip("\"',<>)]}.")  # strip trailing markup / punctuation
        if exclude_host and urlparse(u).netloc.lower() == exclude_host.lower():
            continue
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


_WIN_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(name: str) -> str:
    """Make a name safe to use as a single Windows file name."""
    name = unquote(name)
    name = re.split(r"[\\/]", name)[-1]             # drop any path parts
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)  # invalid on Windows
    name = name.strip(" .")                          # no trailing dots/spaces
    if not name or name in (".", ".."):
        return "download"
    if name.split(".")[0].upper() in _WIN_RESERVED:
        name = "_" + name
    return name[:200]


def _name_from_content_disposition(cd: str) -> str | None:
    # RFC 5987 form first:  filename*=UTF-8''Some%20File.rar
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd, re.I)
    if m:
        charset = m.group(1) or "utf-8"
        try:
            return unquote(m.group(2).strip().strip('"'), encoding=charset)
        except LookupError:
            return unquote(m.group(2).strip().strip('"'))
    # plain form:  filename="Some File.rar"  or  filename=file.rar
    m = re.search(r'filename\s*=\s*"([^"]+)"', cd, re.I) or re.search(
        r"filename\s*=\s*([^;]+)", cd, re.I
    )
    if m:
        return m.group(1).strip()
    return None


def filename_for(url: str, resp: requests.Response | None = None) -> str:
    """
    Best-effort filename: Content-Disposition → URL fragment → URL path.
    Always returns a sanitised single file name.
    """
    if resp is not None:
        cd_name = _name_from_content_disposition(
            resp.headers.get("Content-Disposition", "")
        )
        if cd_name:
            return safe_filename(cd_name)

    parsed = urlparse(url)
    if parsed.fragment:
        return safe_filename(parsed.fragment)

    return safe_filename(parsed.path.strip("/").split("/")[-1])


# ── host resolvers ────────────────────────────────────────────────


def _resolve_fuckingfast(url: str) -> str:
    """
    Resolve a fuckingfast.co page URL to a direct download link.

    The site uses HTMX: a POST to /f<path>/go with the right headers
    returns an Hx-Redirect header containing the real file URL.

    Uses curl_cffi (browser-impersonation TLS) first, falls back to
    plain requests if curl_cffi isn't installed.  Cloudflare blocks
    the Python-requests TLS fingerprint with a 403.
    """
    parsed = urlparse(url)
    # strip the fragment (e.g. #filename.rar) — only the path matters
    source_path = parsed.path.split("#")[0]
    post_url = f"https://fuckingfast.co/f{source_path}/go"

    post_headers = {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.7",
        "Content-Length": "0",
        "Content-Type": "application/x-www-form-urlencoded",
        "Hx-Request": "true",
        "Hx-Current-Url": url,
        "Origin": "https://fuckingfast.co",
        "Referer": url,
        **HEADERS,
    }

    try:
        from curl_cffi import requests as cffi_requests

        sess = cffi_requests.Session(impersonate="chrome")
        # 1) Visit the page to pick up cookies
        sess.get(url, headers=HEADERS, timeout=30)
        # 2) POST to the HTMX endpoint
        resp = sess.post(
            post_url, headers=post_headers,
            timeout=30, allow_redirects=False,
        )
    except ImportError:
        # curl_cffi not installed — try plain requests
        sess = requests.Session()
        sess.get(url, headers=HEADERS, timeout=30)
        resp = sess.post(
            post_url, headers=post_headers,
            timeout=30, allow_redirects=False,
        )

    if resp.status_code not in (200, 302):
        raise RuntimeError(
            f"fuckingfast.co returned {resp.status_code} when resolving link"
        )

    direct = resp.headers.get("Hx-Redirect") or resp.headers.get("Location")
    if not direct:
        raise RuntimeError(
            "fuckingfast.co did not return a download redirect — "
            "the file may have been removed"
        )
    return direct


def resolve_download_url(url: str) -> str:
    """If *url* is a page link that needs resolving, return the direct
    download URL.  Otherwise return *url* unchanged."""
    host = urlparse(url).netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if host in _RESOLVE_HOSTS:
        return _resolve_fuckingfast(url)
    return url


# ── downloading ───────────────────────────────────────────────────


class _Stopped(Exception):
    """Raised inside a download when the user presses Stop."""


def _fmt_eta(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def download_file(
    url: str,
    dest: Path,
    name: str,
    on_progress=None,
    should_stop=lambda: False,
) -> tuple[str, bool]:
    """
    Download *url* into *dest*, resuming a previous partial download.

    Data goes to ``<name>.part`` (name from the original URL, so it is the
    same on every attempt) and is renamed to the final name only once the
    file is complete.  A stopped or failed download keeps its ``.part``
    file, and the next attempt asks the server for just the missing bytes.

    *on_progress(downloaded, total_bytes, bytes_per_sec)* is called
    periodically; *total_bytes* is 0 when unknown.

    Returns ``(final_name, skipped)``.
    """
    dl_url = resolve_download_url(url)
    part = dest / (name + ".part")
    offset = part.stat().st_size if part.exists() else 0

    # identity encoding: byte ranges and Content-Length then refer to the
    # file itself, not a gzip-compressed form of it
    headers = {**HEADERS, "Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"

    with requests.get(
        dl_url, headers=headers, stream=True, timeout=60, allow_redirects=True,
    ) as r:
        if r.status_code == 416 and offset:
            # range not satisfiable: our partial is bad or oversized
            part.unlink()
            raise RuntimeError("server rejected resume; restarting file")
        r.raise_for_status()

        # Content-Disposition from the file server wins; otherwise keep the
        # name from the *original* page URL (not the resolved CDN URL)
        cd_name = _name_from_content_disposition(
            r.headers.get("Content-Disposition", "")
        )
        if cd_name:
            name = safe_filename(cd_name)
        final = dest / name
        if final.exists():
            part.unlink(missing_ok=True)  # stale leftover of a finished file
            return name, True

        # guard: if the host returned an HTML page, don't save it as a .rar
        if "text/html" in r.headers.get("Content-Type", ""):
            raise RuntimeError(
                "Host returned a web page instead of a file — "
                "this download host may need a browser."
            )

        try:
            length = int(r.headers.get("Content-Length", 0))
        except ValueError:
            length = 0

        if r.status_code == 206:
            m = re.match(
                r"bytes\s+(\d+)-\d+/(\d+|\*)",
                r.headers.get("Content-Range", ""),
            )
            if not m or int(m.group(1)) != offset:
                part.unlink(missing_ok=True)
                raise RuntimeError("server sent an unexpected byte range")
            total_bytes = int(m.group(2)) if m.group(2) != "*" else 0
            mode = "ab"
        else:
            # 200: server ignored the Range header — start from scratch
            offset = 0
            total_bytes = length
            mode = "wb"

        downloaded = offset
        session_bytes = 0
        started = last_update = time.monotonic()
        with open(part, mode) as f:
            for chunk in r.iter_content(chunk_size=512 * 1024):
                if should_stop():
                    raise _Stopped()
                if not chunk:
                    continue
                f.write(chunk)
                downloaded += len(chunk)
                session_bytes += len(chunk)
                now = time.monotonic()
                if on_progress and now - last_update >= 0.25:
                    last_update = now
                    speed = session_bytes / max(now - started, 1e-6)
                    on_progress(downloaded, total_bytes, speed)

    if total_bytes and downloaded != total_bytes:
        if downloaded > total_bytes:
            part.unlink(missing_ok=True)  # corrupt; don't resume from it
        raise RuntimeError(
            f"incomplete download ({downloaded} of {total_bytes} bytes)"
        )
    os.replace(part, final)
    return name, False


# ── GUI ────────────────────────────────────────────────────────────


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Paste Downloader")
        self.resizable(False, False)
        self.configure(bg="#1e1e2e")
        self._links: list[str] = []
        self._stop_flag = False
        self._downloading = False
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self):
        if self._downloading and not messagebox.askyesno(
            "Download in progress",
            "A download is still running. Quit anyway?\n\n"
            "The partial file is kept and will resume next time.",
        ):
            return
        self._stop_flag = True
        self.destroy()

    # ── helpers for thread-safe UI updates ──

    def _set_status(self, text: str):
        self.after(0, lambda: self.status_var.set(text))

    def _set_progress(self, value: float):
        self.after(0, lambda: self.progress.configure(value=value))

    def _set_btn(self, btn: tk.Button, **kwargs):
        self.after(0, lambda: btn.configure(**kwargs))

    # ── build ──

    def _build_ui(self):
        C = {  # Catppuccin-ish colours
            "fg": "#cdd6f4", "bg": "#1e1e2e", "surface": "#313244",
            "overlay": "#45475a", "accent": "#cba6f7",
            "blue": "#89b4fa", "green": "#a6e3a1", "red": "#f38ba8",
        }
        pad = {"padx": 12, "pady": 6}

        # ── Title
        tk.Label(
            self, text="Paste Downloader",
            font=("Segoe UI", 14, "bold"), fg=C["accent"], bg=C["bg"],
        ).grid(row=0, column=0, columnspan=3, pady=(14, 4))

        # ── Paste URL
        tk.Label(self, text="Paste URL:", fg=C["fg"], bg=C["bg"],
                 font=("Segoe UI", 10)).grid(row=1, column=0, sticky="e", **pad)
        self.url_var = tk.StringVar()
        tk.Entry(
            self, textvariable=self.url_var, width=56,
            bg=C["surface"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", font=("Segoe UI", 10),
        ).grid(row=1, column=1, columnspan=2, sticky="we", **pad)

        # ── Save folder
        tk.Label(self, text="Save to:", fg=C["fg"], bg=C["bg"],
                 font=("Segoe UI", 10)).grid(row=2, column=0, sticky="e", **pad)
        self.dir_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        tk.Entry(
            self, textvariable=self.dir_var, width=46,
            bg=C["surface"], fg=C["fg"], insertbackground=C["fg"],
            relief="flat", font=("Segoe UI", 10),
        ).grid(row=2, column=1, sticky="we", **pad)
        tk.Button(
            self, text="Browse", bg=C["overlay"], fg=C["fg"],
            relief="flat", font=("Segoe UI", 9), command=self._browse,
        ).grid(row=2, column=2, padx=(0, 12))

        # ── Buttons row
        btn_frame = tk.Frame(self, bg=C["bg"])
        btn_frame.grid(row=3, column=0, columnspan=3, pady=(4, 0))

        self.fetch_btn = tk.Button(
            btn_frame, text="Fetch Links", bg=C["blue"], fg="#1e1e2e",
            relief="flat", font=("Segoe UI", 10, "bold"), command=self._fetch,
        )
        self.fetch_btn.pack(side="left", padx=6)

        self.dl_btn = tk.Button(
            btn_frame, text="Download All", bg=C["green"], fg="#1e1e2e",
            relief="flat", font=("Segoe UI", 10, "bold"),
            state="disabled", command=self._start_download,
        )
        self.dl_btn.pack(side="left", padx=6)

        self.stop_btn = tk.Button(
            btn_frame, text="Stop", bg=C["red"], fg="#1e1e2e",
            relief="flat", font=("Segoe UI", 10, "bold"),
            state="disabled", command=self._stop,
        )
        self.stop_btn.pack(side="left", padx=6)

        # ── File list
        list_frame = tk.Frame(self, bg=C["bg"])
        list_frame.grid(row=4, column=0, columnspan=3, padx=12, pady=6, sticky="we")
        self.listbox = tk.Listbox(
            list_frame, height=12, width=78, bg=C["surface"], fg=C["fg"],
            selectbackground=C["accent"], selectforeground="#1e1e2e",
            relief="flat", font=("Consolas", 8),
        )
        sb = tk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # ── Progress
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor=C["surface"], background=C["green"], thickness=18,
        )
        self.progress = ttk.Progressbar(
            self, length=540, mode="determinate",
            style="Custom.Horizontal.TProgressbar",
        )
        self.progress.grid(row=5, column=0, columnspan=3, padx=12, pady=(4, 0))

        # ── Status
        self.status_var = tk.StringVar(value="Paste a URL and click Fetch Links.")
        tk.Label(
            self, textvariable=self.status_var, fg=C["green"], bg=C["bg"],
            font=("Segoe UI", 9), wraplength=520, justify="center",
        ).grid(row=6, column=0, columnspan=3, pady=(2, 10))

    # ── actions ──

    def _browse(self):
        folder = filedialog.askdirectory(title="Choose download folder")
        if folder:
            self.dir_var.set(folder)

    def _fetch(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Missing URL", "Paste a URL first.")
            return

        self._set_btn(self.fetch_btn, state="disabled")
        self._set_btn(self.dl_btn, state="disabled")
        self._set_status("Decrypting paste…")
        threading.Thread(target=self._fetch_worker, args=(url,), daemon=True).start()

    def _fetch_worker(self, url: str):
        try:
            plaintext = decrypt_paste(url)
            links = extract_links(plaintext, exclude_host=urlparse(url).netloc)
        except Exception as exc:
            # build the message now: `exc` is deleted when this block ends,
            # so a lambda that reads it later would raise NameError
            msg = f"Could not decrypt paste:\n\n{exc or type(exc).__name__}"
            self.after(0, lambda: messagebox.showerror("Fetch failed", msg))
            self._set_status("Error — check the URL and try again.")
            self._set_btn(self.fetch_btn, state="normal")
            if self._links:
                self._set_btn(self.dl_btn, state="normal")
            return

        def _populate():
            self.listbox.delete(0, "end")
            self._links = links
            for i, link in enumerate(links, 1):
                name = filename_for(link)
                self.listbox.insert("end", f"{i:>3}.  {name}")
            if links:
                self.status_var.set(
                    f"Found {len(links)} file(s). Ready to download."
                )
                self.dl_btn.configure(state="normal")
            else:
                self.status_var.set("No download links found in paste.")
                self.dl_btn.configure(state="disabled")
            self.fetch_btn.configure(state="normal")

        self.after(0, _populate)

    def _stop(self):
        self._stop_flag = True
        self._set_btn(self.stop_btn, state="disabled")
        self._set_status("Stopping…")

    def _start_download(self):
        if self._downloading:
            return
        dest = self.dir_var.get().strip()
        if not dest:
            messagebox.showwarning("No folder", "Pick a download folder first.")
            return
        Path(dest).mkdir(parents=True, exist_ok=True)
        self._downloading = True
        self._stop_flag = False
        self._set_btn(self.dl_btn, state="disabled")
        self._set_btn(self.fetch_btn, state="disabled")
        self._set_btn(self.stop_btn, state="normal")
        threading.Thread(
            target=self._download_all, args=(dest,), daemon=True
        ).start()

    def _download_all(self, dest: str):
        total = len(self._links)
        self._set_progress(0)
        self.after(0, lambda: self.progress.configure(maximum=total))
        failed: list[str] = []
        done = 0

        for i, url in enumerate(self._links, 1):
            if self._stop_flag:
                break

            name = filename_for(url)

            # Only finished downloads get their final name (unfinished ones
            # are *.part), so an existing file here is a complete one.
            if (Path(dest) / name).exists():
                self._set_status(f"[{i}/{total}] Skipped (exists): {name}")
                self._set_progress(i)
                done = i
                continue

            ok = False
            for attempt in range(1, MAX_RETRIES + 1):
                if self._stop_flag:
                    break
                try:
                    name = self._download_one(url, Path(dest), i, total, name)
                    ok = True
                    break
                except _Stopped:
                    break
                except Exception as exc:
                    self._set_status(
                        f"[{i}/{total}] Attempt {attempt}/{MAX_RETRIES} "
                        f"failed: {exc}"
                    )
                    if attempt < MAX_RETRIES:
                        time.sleep(2 * attempt)  # back off

            if self._stop_flag:
                break
            if not ok:
                failed.append(name)
            self._set_progress(i)
            done = i

        # ── done ──
        self._set_btn(self.stop_btn, state="disabled")
        self._set_btn(self.dl_btn, state="normal")
        self._set_btn(self.fetch_btn, state="normal")
        self._downloading = False

        if self._stop_flag:
            self._set_status(
                f"Stopped. {done}/{total} file(s) processed. "
                f"Click Download All to resume."
            )
            return

        if failed:
            self._set_status(
                f"Done — {len(failed)} file(s) failed out of {total}."
            )
            msg = "Failed files:\n• " + "\n• ".join(failed)
            self.after(0, lambda: messagebox.showwarning(
                "Some downloads failed", msg,
            ))
        else:
            self._set_status(f"All {total} file(s) downloaded to {dest}")
            self.after(0, lambda: messagebox.showinfo(
                "Done", f"All files saved to:\n{dest}"
            ))

    def _download_one(
        self, url: str, dest: Path, idx: int, total: int, name: str,
    ) -> str:
        """Download one file via download_file(), reporting progress to the UI."""
        self._set_status(f"[{idx}/{total}] Resolving: {name}")

        def progress(done: int, size: int, speed: float):
            mb = done / 1_048_576
            rate = f"{speed / 1_048_576:.1f} MB/s"
            if size:
                pct = done / size * 100
                eta = _fmt_eta((size - done) / speed) if speed > 0 else "--:--"
                self._set_status(
                    f"[{idx}/{total}] {name}  —  {pct:.0f}%  "
                    f"({mb:.1f} / {size / 1_048_576:.1f} MB)  "
                    f"{rate}  ETA {eta}"
                )
                self._set_progress(idx - 1 + done / size)
            else:
                self._set_status(f"[{idx}/{total}] {name}  —  {mb:.1f} MB  {rate}")

        final_name, skipped = download_file(
            url, dest, name,
            on_progress=progress,
            should_stop=lambda: self._stop_flag,
        )
        if skipped:
            self._set_status(f"[{idx}/{total}] Skipped (exists): {final_name}")
        return final_name


# ── entry point ────────────────────────────────────────────────────

if __name__ == "__main__":
    app = App()
    app.mainloop()
