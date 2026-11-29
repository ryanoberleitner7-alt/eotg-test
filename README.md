# EOTG — Eyes on the Ground (auto-updating edition)

A live map of streams happening in places, built from stream titles.
YouTube pins play in-page; Twitch pins play in-page on a plain host.

## Files
- `index.html` — the map page. Loads `pins.json` at runtime, re-checks every 5 minutes.
- `pins.json` — the pin data. Rewritten by the collector; starts with a seed set.
- `collect.py` — the collector (Python, stdlib only).
- `gazetteer.tsv` — place-name index built from GeoNames (cities pop. ≥ 20k, plus
  alternate/local names for cities pop. ≥ 100k).
- `.github/workflows/collect.yml` — runs the collector every 30 minutes and
  commits the new `pins.json`.

## How it updates
1. GitHub Actions runs `collect.py` every 30 minutes.
2. Twitch: the full IRL + Travel & Outdoors categories via the Twitch API
   (hundreds of streams, with channel names and viewer counts).
3. YouTube: live search across 8 place-heavy queries — throttled to about
   every 3 hours because YouTube search quota is expensive (stays under the
   free 10,000 units/day).
4. Titles are classified to places (city names incl. local-language variants,
   aliases like NYC/Saigon, landmarks, flag emojis). Only streams whose titles
   name a place become pins — expect roughly 1 in 7 Twitch IRL streams and a
   similar share of YouTube results. Streams that end drop off next cycle.

## One-time setup (repo secrets)
The collector needs three secrets in this repo:
Settings → Secrets and variables → Actions → New repository secret.

1. **TWITCH_CLIENT_ID** and **TWITCH_CLIENT_SECRET**
   - Go to dev.twitch.tv, sign in, open the Console → "Register Your Application".
   - Name: `EOTG Collector`. OAuth Redirect URL: `http://localhost`.
     Category: Website. Create, then Manage: copy the Client ID, and
     "New Secret" for the client secret.
2. **YOUTUBE_API_KEY**
   - Go to console.cloud.google.com, create a project.
   - APIs & Services → Library → enable "YouTube Data API v3".
   - APIs & Services → Credentials → Create credentials → API key. Copy it.

Then: Actions tab → "Collect live streams" → Run workflow (first run).
After that it runs itself every 30 minutes.

## Notes
- Secrets live only in GitHub Actions — never in the page or the repo files.
- If a source's credentials are missing or a run fails, the collector keeps
  that source's previous pins instead of emptying the map.
- Known limits: sports-team names in titles can misplace a pin (a "Manchester
  United" watch-along pins to Manchester); country names in YouTube titles are
  treated as topics, not locations, and are not pinned.
