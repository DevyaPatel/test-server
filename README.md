# Meta Ads API (FastAPI)

Create, update, delete and publish **campaigns, ad sets and ads** through Meta's
Ads MCP server (`https://mcp.facebook.com/ads`).

## Run

```powershell
cd server
..\.venv\Scripts\python -m pip install -r requirements.txt   # first time only
..\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

- Test pages: http://127.0.0.1:8000/ (prefilled with the Akquah export data)
- API docs (Swagger): http://127.0.0.1:8000/docs

## Auth

Put your token in `server/.env` (copy `.env.example`), then restart the server:

```
META_ACCESS_TOKEN=EAAB...
META_AD_ACCOUNT_ID=2399042347597212
```

Requests without an `Authorization` header then use that token, and the test pages work
without pasting one. A request that sends `Authorization: Bearer <token>` uses its own token
instead. `.env` is git-ignored; `GET /api/config` reports whether a token is set (never the token).

## Endpoints

`{type}` is `campaigns`, `adsets` or `ads`. Account IDs work with or without `act_`.

| Method | Path | What it does |
|---|---|---|
| GET | `/api/accounts/{account}/{type}?state=live\|draft&limit=` | List |
| GET | `/api/accounts/{account}/{type}/{id}?state=` | Get one |
| POST | `/api/accounts/{account}/{type}` | Create (staged as a draft) |
| PATCH | `/api/accounts/{account}/{type}/{id}` | Update name, status (PAUSED/ARCHIVED), budget… |
| DELETE | `/api/accounts/{account}/{type}/{id}` | Delete a **published** object (permanent) |
| DELETE | `…/{id}?draft=true` | Preview discarding an **unpublished draft**; returns `confirmation_token` |
| DELETE | `…/{id}?draft=true&confirmation_token=…` | Discard the draft |
| POST | `/api/accounts/{account}/{type}/{id}/publish` | Publish; body `{"activate": true}` also turns it on |
| POST | `/api/accounts/{account}/{type}/{id}/duplicate` | Copy under the same parent; body `{"copies": 1, "name": "…"}`. Campaign → with all ad sets and ads; ad set → with its ads, same campaign; ad → same ad set. Copies are drafts. |
| GET | `/api/accounts/{account}/ads/{id}/preview?ad_format=` | Ad preview, Meta's reply as is (`preview_html` iframe, `preview_url`). `ad_format`: `MOBILE_FEED_STANDARD` (default), `INSTAGRAM_STANDARD`, `INSTAGRAM_STORY`, `INSTAGRAM_REELS`, `FACEBOOK_STORY_MOBILE`, `FACEBOOK_REELS_MOBILE` |
| GET | `/api/accounts/{account}/ads/{id}/creative` | The ad's creative: `object_story_spec`, `asset_feed_spec`, `image_url`, `thumbnail_url`, `body`, `title`, `call_to_action_type`, `link_url`, `video_id`, plus `video_source_url` for video ads when Meta provides it |
| POST | `/api/accounts/{account}/{type}/{id}/toggle` | Turn on/off; body `{"on": true}` (ACTIVE, can spend) or `{"on": false}` (paused right away) |

The test pages' **List** section shows results as a table with an on/off switch per row,
plus checkboxes and "Turn on / off selected" for several at once.

Money fields are in normal currency units (₹500) and multiplied by `currency_offset`
(default 100) for Meta.

## How Meta's draft mode affects this

- New objects are staged in the Ads Manager draft. Nothing runs until published.
- Publishing a draft campaign publishes its draft ad sets and ads with it.
- `activate: false` publishes paused; `true` turns it on and it can start spending.
- Pausing a published object takes effect immediately; other edits are staged until published.

## Layout

```
app/
  main.py          FastAPI app, error handler, static pages
  mcp_client.py    MCP session + tool calls, error translation
  meta_service.py  API operations -> Meta tool calls
  schemas.py       Request models
  deps.py          Token + account dependencies
  routers/         Same CRUD + publish routes for each entity type
static/            Test pages
```

## Errors

Meta errors come back as `{"error": ...}` with the original Meta message:
`401` bad token, `400` Meta rejected the request (validation), `422` invalid input,
`502` Meta unreachable or unexpected response.
