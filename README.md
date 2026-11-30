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
| GET | `/api/accounts/{account}/campaigns/{id}/budget` | `{"budget": "daily" \| "lifetime" \| null}`: whether the campaign holds the budget (its unpublished draft counts) |

**One budget level.** An ad set can't have its own budget under a campaign that has one (Meta
refuses it, and the create job can hang rather than fail). Creating or updating an ad set with a
budget under such a campaign returns 422 before anything is sent, and the Ad sets page greys out
its budget field once it knows the campaign holds the budget.

The test pages' **List** section shows results as a table with an on/off switch per row,
plus checkboxes and "Turn on / off selected" for several at once.

### Account endpoints

| Method | Path | What it does | Meta tools |
|---|---|---|---|
| GET | `/api/accounts/{account}/overview?date_preset=maximum` | Campaigns, ad sets and ads with spend, clicks, results, the steps to a sale (link clicks, landing page views, adds to cart, checkouts, purchases) and purchase value, budgets, parent IDs (`campaign_id`, `adset_id`) and targeting, plus unpublished drafts | `ads_get_ad_entities` per level + once with `object_state=draft` |
| GET | `/api/accounts/{account}/trend?level=campaign&date_preset=last_30d` | One row per entity per day. Also `since`/`until` (YYYY-MM-DD) instead of `date_preset`, and `ids` to limit | `ads_get_ad_entities` with `time_increment=1` |
| GET | `/api/accounts/{account}/performance?date_preset=last_90d` | Whole-account spend, purchases and purchase value (`spend`, `purchase_value` in normal units; `purchases` a count; null when Meta attributed none) | `ads_get_ad_entities` with `level=ad_account`, fields `amount_spent`, `omni_purchase`, `omni_purchase_values` |
| GET | `/api/accounts/{account}/health` | Checklist: account active, payment method, Page access, Instagram linked to the Page; plus currency and minimum daily budget | `ads_get_ad_accounts`, `ads_get_ad_account_pages`, `ads_get_pages_for_business`, `ads_get_ig_accounts` |
| GET | `/api/accounts/{account}/issues?object_ids=1,2` | Draft `active_errors` / `publish_error` and delivery-blocking errors (disapproved, payment…) | `ads_get_ad_entities` (draft), `ads_get_errors` |

`date_preset` accepts Meta's presets (`today`, `last_7d`, `last_30d`, `this_month`, `maximum`…).
Money values come back as `{"value": "…", "unit": "INR"}`. `trend` doesn't use
`ads_insights_performance_trend`: that tool takes no date range and has no campaign level.
If one of several reads fails, the others are still returned and `errors` names the failed one.

### Carousel ads

Add `cards` (2–10) to the creative on `POST /api/accounts/{account}/ads`, without
`image_hash` / `image_url` / `video_url`:

```json
"cards": [{"image_url": "https://…/1.jpg", "link": "https://…", "headline": "…", "description": "…"},
          {"image_hash": "…", "headline": "…"}]
```

Each card needs `image_url`, `image_hash` or `video_id`. A card without `link` or
`call_to_action_type` uses the creative's `link_url` / `call_to_action_type`.

### Video ads

`POST /api/accounts/{account}/ads` accepts a video creative instead of an image:

```json
"creative": {"video_url": "https://…/clip.mp4", "thumbnail_url": "https://…/cover.jpg",
             "message": "…", "headline": "…", "link_url": "https://…", "call_to_action_type": "SHOP_NOW",
             "page_id": "…", "instagram_user_id": "…"}
```

1. The video is uploaded to the ad account: Meta fetches `video_url` itself
   (`ads_creative_upload_media`); if it can't, the server downloads the file and uploads it
   (`ads_create_upload_url` → POST → `ads_finalize_upload`). Public MP4/MOV, up to 500 MB.
2. The server waits until Meta has processed the video (`ads_get_ad_videos`, status `ready`;
   up to `META_VIDEO_READY_TIMEOUT` seconds, default 300).
3. The creative is built with `video_id` and the thumbnail as its cover image; Meta turns this
   into `object_story_spec.video_data`.

If processing takes longer, the call returns 504 with the `video_id`: retry with
`"video_id": "<that id>"` instead of `video_url` to reuse it without uploading again.
The response includes `"video": {"video_id": …, "uploaded": true|false}`.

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
