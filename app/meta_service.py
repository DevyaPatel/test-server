"""Business logic: translate API operations into Meta Ads MCP tool calls.

Meta's MCP server runs in draft mode: creates and most edits are staged in the
Ads Manager draft and only take effect once published (`publish`).
"""

import json
from typing import Literal

from .mcp_client import MetaError, MetaMCP
from .schemas import (AdCreate, AdSetCreate, AdSetUpdate, AdUpdate, CampaignCreate,
                      CampaignUpdate, Targeting)

EntityType = Literal["campaign", "ad_set", "ad"]
LEVEL = {"campaign": "campaign", "ad_set": "adset", "ad": "ad"}  # ads_get_ad_entities naming

CREATE_JOB = "create_and_launch_new_ads"
UPDATE_JOB = "update_existing_campaigns"
READ_JOB = "report_measure_or_look_up"
REQUEST = "create and publish and delete and update ads, adsets and campaigns"


# ------------------------------------------------------------------ helpers
def _money(value: float | None, offset: int) -> int | None:
    return None if value is None else round(value * offset)


def _find(obj, keys):
    """Depth-first search for the first non-empty value under any of `keys`."""
    if isinstance(obj, dict):
        for k in keys:
            if obj.get(k):
                return str(obj[k])
        for v in obj.values():
            if (found := _find(v, keys)) is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            if (found := _find(v, keys)) is not None:
                return found
    return None


def _new_id(resp: dict, *keys: str) -> str:
    found = _find(resp, list(keys)) or (str(resp["id"]) if resp.get("id") else None)
    if not found:
        raise MetaError(502, {"error": "Meta did not return an ID", "response": resp})
    return found


def _targeting(t: Targeting) -> str:
    spec: dict = {"geo_locations": {"countries": t.countries}, "age_min": t.age_min}
    if t.age_range:
        spec["age_range"] = list(t.age_range)
    return json.dumps(spec)


def _common(account: str, job: str) -> dict:
    return {"ad_account_id": account, "advertiser_job": job, "advertiser_request": REQUEST}


# ------------------------------------------------------------------ reads
async def list_entities(mcp: MetaMCP, account: str, entity: EntityType, state: str,
                        limit: int | None, ids: list[str] | None = None) -> dict:
    resp = await mcp.call("ads_get_ad_entities", {
        **_common(account, READ_JOB),
        "level": LEVEL[entity],
        "object_state": state,
        "limit": limit,
        "object_ids": ids or None,
        "fields": ["id", "name", "status", "effective_status"],
    })
    # Meta returns the rows as a JSON-encoded string under "ad_entities"; decode it.
    if isinstance(resp.get("ad_entities"), str):
        try:
            resp["ad_entities"] = json.loads(resp["ad_entities"])
        except json.JSONDecodeError:
            pass
    return resp


# ------------------------------------------------------------------ creates
async def create_campaign(mcp: MetaMCP, account: str, b: CampaignCreate) -> dict:
    cbo = b.daily_budget is not None or b.lifetime_budget is not None
    resp = await mcp.call("ads_create_campaign", {
        **_common(account, CREATE_JOB),
        "campaign_name": b.name,
        "objective": b.objective,
        "buying_type": b.buying_type,
        "special_ad_categories": json.dumps(b.special_ad_categories),
        "campaign_daily_budget": _money(b.daily_budget, b.currency_offset),
        "campaign_lifetime_budget": _money(b.lifetime_budget, b.currency_offset),
        "campaign_bid_strategy": b.bid_strategy if cbo else None,  # bid strategy is CBO-only
        "campaign_start_time": b.start_time,
        "campaign_stop_time": b.stop_time,
        "hide_ui": True,
    })
    return {"id": _new_id(resp, "campaign_id"), "response": resp}


async def create_ad_set(mcp: MetaMCP, account: str, b: AdSetCreate) -> dict:
    resp = await mcp.call("ads_create_ad_set", {
        **_common(account, CREATE_JOB),
        "campaign_id": b.campaign_id,
        "ad_set_name": b.name,
        "optimization_goal": b.optimization_goal,
        "billing_event": b.billing_event,
        "destination_type": b.destination_type,
        "promoted_object": json.dumps(b.promoted_object) if b.promoted_object else None,
        "targeting": _targeting(b.targeting),
        "daily_budget": _money(b.daily_budget, b.currency_offset),
        "lifetime_budget": _money(b.lifetime_budget, b.currency_offset),
        "bid_strategy": b.bid_strategy,
        "start_time": b.start_time,
        "end_time": b.end_time,
        "hide_ui": True,
    })
    return {"id": _new_id(resp, "ad_set_id", "adset_id"), "response": resp}


async def create_ad(mcp: MetaMCP, account: str, b: AdCreate) -> dict:
    if not b.creative_id and not b.creative:
        raise MetaError(422, "Provide creative_id or creative.")
    out: dict = {}
    creative_id = b.creative_id
    if not creative_id:
        c = b.creative
        if not (c.image_hash or c.image_url):
            raise MetaError(422, "creative needs image_hash or image_url.")
        cresp = await mcp.call("ads_create_creative", {
            **_common(account, CREATE_JOB),
            "name": b.name,
            "page_id": c.page_id,
            "instagram_user_id": c.instagram_user_id,
            "image_hash": c.image_hash or None,
            "image_url": None if c.image_hash else c.image_url,
            "link_url": c.link_url,
            "message": c.message,
            "headline": c.headline,
            "description": c.description,
            "call_to_action_type": c.call_to_action_type,
            "url_tags": c.url_tags,
        })
        creative_id = _new_id(cresp, "creative_id")
        out["creative"] = {"id": creative_id, "response": cresp}
    resp = await mcp.call("ads_create_ad", {
        **_common(account, CREATE_JOB),
        "ad_set_id": b.ad_set_id,
        "ad_name": b.name,
        "creative": json.dumps({"creative_id": creative_id}),
        "hide_ui": True,
    })
    return {"id": _new_id(resp, "ad_id"), "creative_id": creative_id, "response": resp, **out}


# ------------------------------------------------------------------ updates
def campaign_fields(b: CampaignUpdate) -> dict:
    return {"name": b.name, "status": b.status,
            "daily_budget": _money(b.daily_budget, b.currency_offset),
            "lifetime_budget": _money(b.lifetime_budget, b.currency_offset),
            "bid_strategy": b.bid_strategy, "start_time": b.start_time, "stop_time": b.stop_time}


def ad_set_fields(b: AdSetUpdate) -> dict:
    return {"name": b.name, "status": b.status,
            "daily_budget": _money(b.daily_budget, b.currency_offset),
            "lifetime_budget": _money(b.lifetime_budget, b.currency_offset),
            "targeting": json.loads(_targeting(b.targeting)) if b.targeting else None,
            "end_time": b.end_time}


def ad_fields(b: AdUpdate) -> dict:
    return {"name": b.name, "status": b.status,
            "creative": {"creative_id": b.creative_id} if b.creative_id else None}


async def update_entity(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str,
                        fields: dict) -> dict:
    fields = {k: v for k, v in fields.items() if v is not None}
    if not fields:
        raise MetaError(422, "Nothing to update: send at least one field.")
    return await mcp.call("ads_update_entity", {
        **_common(account, UPDATE_JOB),
        "entity_type": entity, "entity_id": entity_id,
        "fields": json.dumps(fields), "hide_ui": True,
    })


# ------------------------------------------------------------------ delete / publish
async def delete_entity(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str) -> dict:
    """Delete a published entity (status=DELETED). Permanent."""
    return await update_entity(mcp, account, entity, entity_id, {"status": "DELETED"})


async def discard_draft(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str,
                        confirmation_token: str | None) -> dict:
    """Remove an unpublished draft. Without a token this only previews what would go."""
    return await mcp.call("ads_update_entity", {
        **_common(account, UPDATE_JOB),
        "entity_type": entity, "entity_id": entity_id,
        "discard_draft_changes": True,
        "confirmation_token": confirmation_token,
    })


async def publish(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str,
                  activate: bool) -> dict:
    """Publish staged changes. A staged campaign publishes with its ad sets and ads."""
    return await mcp.call("ads_activate_entity", {
        **_common(account, UPDATE_JOB),
        "entity_type": entity, "entity_id": entity_id,
        "publish_as_active": activate,
    })


async def set_running(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str,
                      on: bool) -> dict:
    """Turn an entity on or off.

    Off: a status-only PAUSED update, which Meta applies to the live object immediately.
    On: ads_activate_entity with publish_as_active (Meta rejects ACTIVE via update).
    """
    if on:
        resp = await publish(mcp, account, entity, entity_id, activate=True)
    else:
        resp = await mcp.call("ads_update_entity", {
            **_common(account, UPDATE_JOB),
            "entity_type": entity, "entity_id": entity_id,
            "fields": json.dumps({"status": "PAUSED"}), "hide_ui": True,
        })
    return {"id": entity_id, "on": on, "response": resp}


async def duplicate(mcp: MetaMCP, account: str, entity: EntityType, entity_id: str,
                    copies: int, name: str | None) -> dict:
    """Copy an entity under its current parent, as draft copies.

    Meta deep-copies: a campaign copy includes its ad sets and ads, an ad set copy
    includes its ads. Leaving out destination_parent_id keeps the copy in the same
    campaign (ad set) or ad set (ad).
    """
    resp = await mcp.call("ads_duplicate_entity", {
        **_common(account, UPDATE_JOB),
        "entity_type": entity,
        "copy_requests": [{"entity_id": entity_id, "copy_count": copies}],
        "name": name if copies == 1 else None,  # Meta allows a custom name for a single copy only
    })
    return {"source_id": entity_id, "copies": copies, "response": resp}


# ------------------------------------------------------------------ ad preview / creative
AdFormat = Literal["MOBILE_FEED_STANDARD", "INSTAGRAM_STANDARD", "INSTAGRAM_STORY",
                   "INSTAGRAM_REELS", "FACEBOOK_STORY_MOBILE", "FACEBOOK_REELS_MOBILE"]

CREATIVE_FIELDS = ["object_story_spec", "asset_feed_spec", "image_url", "thumbnail_url", "body",
                   "title", "call_to_action_type", "link_url", "video_id"]


def _decode(value):
    """Meta often wraps lists/objects as JSON strings; unwrap them recursively."""
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return _decode(json.loads(value))
        except json.JSONDecodeError:
            return value
    if isinstance(value, dict):
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _dicts(obj):
    """Every dict anywhere in obj, outermost first."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _dicts(v)


def _all_values(obj, key: str) -> list:
    """Every value stored under `key` anywhere in obj."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and v:
                out.append(v)
            out += _all_values(v, key)
    elif isinstance(obj, list):
        for v in obj:
            out += _all_values(v, key)
    return out


async def ad_preview(mcp: MetaMCP, ad_id: str, ad_format: str) -> dict:
    """Meta's preview reply, unchanged (preview_url, preview_html iframe, previews, …)."""
    # ads_get_ad_preview takes no ad_account_id: the account comes from the ad.
    return await mcp.call("ads_get_ad_preview", {
        "advertiser_job": READ_JOB, "advertiser_request": REQUEST,
        "ad_id": ad_id, "ad_format": ad_format,
    })


async def _ad_creative_id(mcp: MetaMCP, account: str, ad_id: str) -> str | None:
    live = _decode(await mcp.call("ads_get_ad_entities", {
        **_common(account, READ_JOB), "level": "ad", "object_ids": [ad_id],
        "fields": ["id", "creative_id"],
    }))
    if found := _find(live, ["creative_id"]):
        return found
    # Unpublished ads only exist in the draft, where the creative sits under values.creative.new.
    draft = _decode(await mcp.call("ads_get_ad_entities", {
        **_common(account, READ_JOB), "level": "ad", "object_ids": [ad_id], "object_state": "draft",
    }))
    return _find(draft, ["creative_id"])


async def ad_creative(mcp: MetaMCP, account: str, ad_id: str) -> dict:
    creative_id = await _ad_creative_id(mcp, account, ad_id)
    if not creative_id:
        raise MetaError(404, f"No creative found for ad {ad_id} (check the ad ID and account).")
    resp = _decode(await mcp.call("ads_get_creatives", {
        **_common(account, READ_JOB), "creative_ids": [creative_id], "fields": CREATIVE_FIELDS,
    }))
    creative = next((d for d in _dicts(resp) if str(d.get("id")) == creative_id), resp)

    # Video ads: look up a playable URL for each video the creative uses (best effort).
    video_ids = list(dict.fromkeys(str(v) for v in _all_values(creative, "video_id")))
    sources: dict[str, str | None] = {}
    if video_ids:
        try:
            vresp = _decode(await mcp.call("ads_get_ad_videos", {
                **_common(account, READ_JOB), "video_ids": video_ids,
                "fields": ["id", "download_hd_url"],
            }))
            sources = {str(d["id"]): d.get("download_hd_url")
                       for d in _dicts(vresp) if "id" in d and "download_hd_url" in d}
        except MetaError:
            pass  # the creative is still useful without the video URL
    return {
        "ad_id": ad_id,
        "creative_id": creative_id,
        "creative": creative,
        "video_source_url": next((u for u in sources.values() if u), None),
        "video_sources": sources or None,
    }
