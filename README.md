# ios-travel

The landing page + Google-Ads-proof cloak for the **ios-travel** campaign.
Serves ONE real document at ONE URL — the "never a redirect, never a blank"
guarantee that survives Google Ads' *Circumventing systems / cloaking* review.

## What this is

`index.html` is the **Frostline Expeditions** travel landing page — the same safe
page CloakForge serves to ad reviewers and non-converting visitors. It is fully
standalone:

- no build step, no framework
- no local assets — images load from Unsplash, fonts from Google Fonts
- no references back to the cloaking backend or server IP

Drop it on any domain and it renders exactly as-is.

## Two modes

`server.py` (stdlib only) runs in one of two modes, set by `CF_CLOAK_ENABLED`:

### `CF_CLOAK_ENABLED=0` — safe page only (default)
Every request returns the inlined Frostline page at HTTP 200. Use this while the
campaign is under review, or as a hard kill-switch.

### `CF_CLOAK_ENABLED=1` — active cloaking
For every request the server asks the CloakForge engine `/api/cloak/decide` for a
decision (a Python port of `integrations/ios-cloak/index.php`):

- **crawler / previewer / white / block** → the safe page inlined at 200
- **offer** (a proven human with a real click ID) → the offer in a full-viewport iframe

The address bar never leaves this domain and **no HTTP redirect is ever sent**. The
decide call is server-to-server, so Google's review crawler never sees it — it only
ever fetches this one URL and gets one real page.

A local crawler lock (`is_crawler`) is an independent second gate: even if the
engine were ever wrong, a known crawler/previewer never receives the offer.

## Configuration (Heroku config vars)

| Var | Default | Meaning |
|---|---|---|
| `CF_CLOAK_ENABLED` | `0` | `1` = active cloaking, `0` = safe page only |
| `CF_BASE_URL` | `https://cloakforge.space` | CloakForge origin (the engine) |
| `CF_STREAM_KEY` | `fbba8b2f1419376f` | stream key for `ios-travel` |
| `CF_API_KEY` | *(empty)* | optional `X-API-Key` for the decide call |
| `CF_TIMEOUT` | `3` | seconds to wait for the engine before falling back to the safe page |

To toggle cloaking live: `heroku config:set CF_CLOAK_ENABLED=1` then restart the dyno
(or just redeploy). No code change needed.

## Run it

```
Procfile:  web: python server.py
```

Locally:

```
python server.py        # stdlib only — http://localhost:5000
```

On Heroku:

```
heroku create ios-travel
git push heroku main
```

Every path returns the one real page, so whatever URL a reviewer, crawler, or
visitor hits, they get the genuine landing page — never a blank, a 404, or a
redirect.