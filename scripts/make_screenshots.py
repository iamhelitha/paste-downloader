"""Capture docs/images screenshots of the real app window, with demo data.

No network access: the paste URL and file names are made up.  Windows only.
"""
import ctypes
import sys
import time
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
out = repo / "docs" / "images"
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(repo))

ctypes.windll.shcore.SetProcessDpiAwareness(2)  # real pixel coordinates

from PIL import ImageGrab  # noqa: E402
import paste_downloader as pd  # noqa: E402

files = [f"Sample-Project-v2.4.part{i:02d}.rar" for i in range(1, 9)]
files += ["Optional-Extras.bin", "Optional-Soundtrack.bin"]

app = pd.App()
app.attributes("-topmost", True)
app.url_var.set("https://paste.example.com/?a1b2c3d4e5f6#7Hq9xZtW3mKp2vRbN8cYfL")
app.dir_var.set(r"D:\Downloads\Sample Project")
app._links = [f"https://host.example/{i}#{n}" for i, n in enumerate(files)]
for i, n in enumerate(files, 1):
    app.listbox.insert("end", f"{i:>3}.  {n}")


def grab(name):
    app.update()
    time.sleep(0.6)
    app.update()
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(out / name)
    print("saved", out / name, w, h)


# 1) links fetched
app.status_var.set(f"Found {len(files)} file(s). Ready to download.")
app.dl_btn.configure(state="normal")
app.update()
grab("screenshot-fetched.png")

# 2) downloading
app.dl_btn.configure(state="disabled")
app.fetch_btn.configure(state="disabled")
app.stop_btn.configure(state="normal")
app.progress.configure(maximum=len(files), value=2.62)
app.listbox.selection_set(2)
app.status_var.set(
    f"[3/{len(files)}] {files[2]}  —  62%  (310.4 / 500.0 MB)  24.8 MB/s  ETA 0:08"
)
grab("screenshot-downloading.png")
app.destroy()
