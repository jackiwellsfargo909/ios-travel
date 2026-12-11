# ios-travel

The attractive landing page (safe page) for the **ios-travel** campaign, served
as a single self-contained HTML document.

## What this is

`index.html` is the **Frostline Expeditions** travel landing page — the same safe
page CloakForge serves to ad reviewers and non-converting visitors. It is fully
standalone:

- no build step, no framework
- no local assets — images load from Unsplash, fonts from Google Fonts
- no references back to the cloaking backend or server IP

Drop it on any domain and it renders exactly as-is.

## Run it

A dependency-free Python server (`server.py`) serves the page on the port the
host injects (Heroku's `$PORT`):

```
Procfile:  web: python server.py
```

Locally:

```
python server.py        # stdlib only — http://localhost:8000
```

On Heroku:

```
heroku create ios-travel
git push heroku main
```

Every path returns the one real page, so whatever URL a reviewer, crawler, or
visitor hits, they get the genuine landing page — never a blank, a 404, or a
redirect.