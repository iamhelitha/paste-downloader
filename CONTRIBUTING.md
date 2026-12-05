# Contributing to Paste Downloader

Thanks for taking the time to help! Every kind of contribution is welcome:
bug reports, ideas, documentation fixes, support for new download hosts, and
code.

## Reporting a bug or asking for a feature

[Open an issue](../../issues/new) and include:

- what you did, what you expected, and what happened instead
- the message shown in the app's status line or error box
- your Windows version, and whether you used the `.exe` or ran from source

Please **don't** post full paste links in issues: the part after `#` is the
decryption key. Replace it with something like `#KEY`.

## Setting up

You need Python 3.9 or newer on Windows.

```bash
git clone https://github.com/iamhelitha/paste-downloader.git
cd paste-downloader
pip install -r requirements.txt -r requirements-dev.txt
python paste_downloader.py      # run the app
python -m pytest                # run the tests
```

## Sending a pull request

1. Fork the repository and create a branch from `main`.
2. Make your change. Keep it focused: one fix or feature per pull request.
3. Add or update tests in `tests/` when you change behaviour. Tests must not
   use the network; see `FakeResponse` in the existing tests for how to fake
   server responses.
4. Run `python -m pytest` and check the app still starts.
5. Add a line for your change under a new or existing version heading in
   [CHANGELOG.md](CHANGELOG.md).
6. Open the pull request and describe what it changes and why. The tests run
   automatically on every pull request.

## Adding a download host

Some hosts link to a web page rather than the file itself. To support one:

1. Write a `_resolve_<host>(url) -> str` function in `paste_downloader.py`
   that returns the direct file URL (see `_resolve_fuckingfast`).
2. Add the host name to `_RESOLVE_HOSTS` and call your function from
   `resolve_download_url`.
3. Add a test that fakes the host's responses.

## Updating the screenshots and cover image

If you change how the app looks, regenerate the images in `docs/images/`
(Windows only, needs `pip install pillow`):

```bash
python scripts/make_screenshots.py
python scripts/make_cover.py
```

The screenshots use made-up demo data and need no network access. Keep the
window visible on screen while the script runs.

## Releases

Maintainers release by adding a `## vX.Y.Z` section to `CHANGELOG.md` and
pushing a matching `vX.Y.Z` tag. The workflow runs the tests, builds the
`.exe`, and publishes it as a pre-release with that changelog section as its
notes; it becomes a full release once it has been tested.

## Code of conduct

Be kind and patient with each other. Everyone here is volunteering their
time.
