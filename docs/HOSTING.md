# Hosting Tableraid

Tableraid is one self-contained web app: a single Python server that serves both the page and
the game's API. It lives in its own repo and is deployed on its own. A website that lists it
only needs its address.

## For the website project

- **Link to it, nothing more.** Give Tableraid its own subdomain (e.g. `tableraid.example.com`)
  and put a normal link to it on the site. No shared code or database; sign-in is described below.
- **It must be at the root of its address.** The page asks for `/api/...` and `/images/...`,
  so `example.com/tableraid` won't work without changes here.
- **HTTPS is required.** Over plain `http://` (other than localhost) browsers withhold a
  function the page needs, and it won't start.
- **For the menu entry:** name "Tableraid", "Lead a party of heroes against raid bosses on a
  tactical grid", 1 or 2 players, best on a computer (mouse and keyboard). Pictures are served by the
  game itself, e.g. `/images/sael.png` or `/images/como.png`.
- **Is it up?** `GET /api/health` answers `{"status": "ok"}`.

## What the host must provide

| Need | Detail |
|---|---|
| Runs a container, always on | Built from the `Dockerfile` in the repo root. A static host (GitHub Pages) can't run it. |
| Port | The app listens on `PORT`, or 8000 if that isn't set. Plain HTTP; the host adds HTTPS. |
| One copy, one process | Live games are in the server's memory, so don't scale to several instances or workers. |
| Persistent disk at `/data` | Holds games in progress (a few KB to tens of KB each) and the leaderboard. Without it the app runs, but a deploy ends everyone's game and empties the leaderboard. |
| Long-lived responses | A two-player fight keeps `/api/duo/events` open for each player (server-sent events), so the host must not buffer it. If it's cut off, the page reconnects. |
| Health check path | `/api/health` |

No secrets or API keys. The server must be able to reach `https://aphyerlight.com`, for the key
that checks sign-in cookies. Optional settings (environment variables):

| Variable | In the container | Meaning |
|---|---|---|
| `TABLERAID_SAVE_DIR` | `/data/saves` | Where games in progress and the leaderboard (`leaderboard.json`, `leaderboard_replays/`) are saved, and `signing.key`, which tells real campaign exports from edited ones: keep it private. `off` keeps all this in memory only. |
| `TABLERAID_SAVE_DAYS` | 30 | Days a guest's untouched game, or a fight's replay, is kept. Signed-in players' campaigns are kept for good. |
| `TABLERAID_LOG_DIR` | `/data/logs` | Where fight logs, which Watch Replay plays, are kept; `off` records none. About 35 KB for a 13-round fight. |
| `TABLERAID_LOGS_PER_PLAYER` | 30 | Fights kept per browser, each listed only in the browser that played it. 0 gives one shared list that is never trimmed, of full logs (about 1 MB a fight) that `review_log.py` can read. |
| `PLAYER_SITE` | `https://aphyerlight.com` | The site that signs players in. Only changed for testing. |

## Running it

```bash
# As it will be hosted, at http://localhost:8000
docker build -t tableraid .
docker run -p 8000:8000 -v tableraid-data:/data tableraid

# Without Docker, from the repo root
pip install -r requirements.txt
cd frontend && npm ci && npm run build && cd ..
python -m uvicorn api.main:app
```

The Docker build uses what's in the folder; a host that builds from GitHub sees only what's
been committed and pushed, including `frontend/public/images/`.

## The main site's bar and accounts

Tableraid follows the games kit guide at https://aphyerlight.com/kit/v1/guide.md.

- `frontend/index.html` loads the bar at the top of the page. Full-height screens subtract
  `--site-bar-height`, which is 0 when the bar isn't there.
- `player.py` is the main site's file, **copied unchanged**: replace it with a newer copy rather
  than editing it. It reads the `player` cookie and says who is playing, or that it's a guest.
- A signed-in player has one campaign, kept under their player id. Guests' campaigns, and all
  single fights, belong to the browser tab.
- On `localhost` everyone is a guest. `test_player_campaigns.py` signs its own cookies.

## What happens to games

- **Restart or deploy:** fights and campaigns carry on where they were, on the player's next click.
- **A deploy that changes the rules or numbers** a fight in progress has already used: that fight
  starts over from hero placement, with a message. Campaign progress is kept and it isn't a loss.
  How this works is described in `api/session_store.py`.
- **Closing the browser tab:** a signed-in player's campaign is there next time, on any device.
  A guest's campaign and any single fight are tied to the tab, so they can't be reopened; a guest
  can export the campaign's save string first.
- **Two-player fights** (`/?duo=<code>`): carry on after a restart too. Closing the tab doesn't lose a
  player's place: the link offers it again in the same browser. If someone doesn't come back, the other
  player can let whoever opens the link next take over.
- **Two-player campaigns** work the same way, under the same kind of link. They count as guests' games,
  signed in or not: one nobody touches for `TABLERAID_SAVE_DAYS` is deleted.
- **Signing in partway through a guest campaign:** it becomes the player's. If they already have
  one, the home screen lets them choose.
