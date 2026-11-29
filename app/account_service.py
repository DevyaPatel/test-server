"""Account-level reads: overview, daily trend, account health, publish/delivery issues."""

import asyncio
from typing import Literal

from .mcp_client import MetaError, MetaMCP
from .meta_service import READ_JOB, _common, _decode, _dicts

DatePreset = Literal[
    "today", "yesterday", "this_month", "last_month", "this_quarter", "maximum", "data_maximum",
    "last_3d", "last_7d", "last_14d", "last_28d", "last_30d", "last_90d", "last_week_mon_sun",
    "last_week_sun_sat", "last_quarter", "last_year", "this_week_mon_today", "this_week_sun_today",
    "this_year"]
Level = Literal["campaign", "adset", "ad"]

METRICS = ["amount_spent", "impressions", "reach", "clicks", "ctr", "cpc", "cpm",
           "results", "cost_per_result", "link_click", "omni_landing_page_view", "omni_add_to_cart",
           "omni_initiated_checkout", "omni_purchase", "omni_purchase_values"]
FIELDS = {
    "campaign": ["id", "name", "status", "effective_status", "objective", "daily_budget",
                 "lifetime_budget", "budget_remaining", "bid_strategy", "start_time", "stop_time"],
    "adset": ["id", "name", "status", "effective_status", "campaign_id", "campaign_name",
              "daily_budget", "lifetime_budget", "budget_remaining", "optimization_goal",
              "targeting", "start_time", "end_time"],
    "ad": ["id", "name", "status", "effective_status", "campaign_id", "campaign_name", "adset_id",
           "adset_name", "creative_id"],
}
MAX_PAGES = 10


def _rows(resp: dict, key: str) -> list:
    rows = _decode(resp).get(key)
    return rows if isinstance(rows, list) else []


def _next_cursor(resp: dict) -> str | None:
    resp = _decode(resp)
    return (resp.get("pagination") or {}).get("next_cursor") or resp.get("next_cursor")


async def _entities(mcp: MetaMCP, account: str, level: str, args: dict) -> list:
    """All pages of ads_get_ad_entities (live) for one level."""
    out, cursor = [], None
    for _ in range(MAX_PAGES):
        resp = await mcp.call("ads_get_ad_entities", {
            **_common(account, READ_JOB), "level": level, "include_additional_context": False,
            "cursor": cursor, **args})
        out += _rows(resp, "ad_entities")
        if args.get("object_ids") or not (cursor := _next_cursor(resp)):
            break
    return out


async def _drafts(mcp: MetaMCP, account: str, object_ids: list[str] | None = None) -> list:
    out, cursor = [], None
    for _ in range(MAX_PAGES):
        resp = await mcp.call("ads_get_ad_entities", {
            **_common(account, READ_JOB), "object_state": "draft", "object_ids": object_ids,
            "limit": None if object_ids else 25, "cursor": cursor})
        out += _rows(resp, "ad_drafts")
        if not (cursor := _next_cursor(resp)):
            break
    return out


async def _safe(coro):
    """Run one Meta call; return (result, error) so one failure doesn't sink the response."""
    try:
        return await coro, None
    except MetaError as e:
        return None, {"status": e.status_code, "error": e.detail}


# ------------------------------------------------------------------ overview
async def overview(mcp: MetaMCP, account: str, date_preset: str) -> dict:
    """Campaigns, ad sets and ads with stats, budgets and parent IDs, plus unpublished drafts."""
    args = {lvl: {"fields": FIELDS[lvl] + METRICS, "date_preset": date_preset, "limit": 100}
            for lvl in FIELDS}
    (campaigns, e1), (adsets, e2), (ads, e3), (drafts, e4) = await asyncio.gather(
        _safe(_entities(mcp, account, "campaign", args["campaign"])),
        _safe(_entities(mcp, account, "adset", args["adset"])),
        _safe(_entities(mcp, account, "ad", args["ad"])),
        _safe(_drafts(mcp, account)),
    )
    if e1 and e2 and e3:  # nothing worked: report Meta's error as the response
        raise MetaError(e1["status"], e1["error"])
    errors = {k: e for k, e in {"campaigns": e1, "adsets": e2, "ads": e3, "drafts": e4}.items() if e}
    return {"account_id": account, "date_preset": date_preset,
            "campaigns": campaigns or [], "adsets": adsets or [], "ads": ads or [],
            "drafts": drafts or [], "errors": errors or None}


# ------------------------------------------------------------------ trend
async def trend(mcp: MetaMCP, account: str, level: str, date_preset: str | None,
                since: str | None, until: str | None, ids: list[str] | None) -> dict:
    """One row per entity per day (time_increment=1) for the date filter on Reports."""
    if since or until:
        if not (since and until):
            raise MetaError(422, "Send both since and until (YYYY-MM-DD), or use date_preset.")
        date = {"time_range": f'{{"since":"{since}","until":"{until}"}}'}
    else:
        date = {"date_preset": date_preset or "last_30d"}
    rows = await _entities(mcp, account, level, {
        "fields": ["id", "name"] + METRICS, "time_increment": "1", "object_ids": ids or None,
        "limit": None if ids else 500, **date})
    return {"account_id": account, "level": level, **date, "rows": rows}


# ------------------------------------------------------------------ performance
def _amount(value) -> float | None:
    """Meta's money comes as {"value": "68.32", "unit": "INR"}; counts come as plain numbers."""
    if isinstance(value, dict):
        value = value.get("value")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


async def performance(mcp: MetaMCP, account: str, date_preset: str) -> dict:
    """Whole-account spend and Meta-attributed purchases and their value, for every campaign in
    the account (not only ones made through this API). Nulls: Meta counted none."""
    rows = await _entities(mcp, account, "ad_account", {
        "fields": ["amount_spent", "omni_purchase", "omni_purchase_values"],
        "date_preset": date_preset})
    row = rows[0] if rows else {}
    spent = row.get("amount_spent")
    return {"account_id": account, "date_preset": date_preset,
            "currency": spent.get("unit") if isinstance(spent, dict) else None,
            "spend": _amount(spent) or 0.0,
            "purchases": _amount(row.get("omni_purchase")),
            "purchase_value": _amount(row.get("omni_purchase_values"))}


# ------------------------------------------------------------------ health
async def _find_account(mcp: MetaMCP, account: str) -> dict | None:
    cursor = None
    for _ in range(MAX_PAGES):
        resp = _decode(await mcp.call("ads_get_ad_accounts", {
            "advertiser_job": READ_JOB, "advertiser_request": "account health", "limit": 50,
            "cursor": cursor}))
        for d in _dicts(resp):
            if str(d.get("ad_account_id") or d.get("id") or "").removeprefix("act_") == account:
                return d
        if not (cursor := resp.get("next_cursor")):
            return None
    return None


def _list(resp, key: str) -> list:
    if resp is None:
        return []
    v = _decode(resp).get(key)
    return v if isinstance(v, list) else []


async def health(mcp: MetaMCP, account: str) -> dict:
    """Account status, payment method, Page access and linked Instagram, plus a checklist."""
    common = _common(account, READ_JOB)
    (acct, e_acct), (pages, e_pages), (ig, e_ig) = await asyncio.gather(
        _safe(_find_account(mcp, account)),
        _safe(mcp.call("ads_get_ad_account_pages", common)),
        _safe(mcp.call("ads_get_ig_accounts", common)),
    )
    if e_acct and e_pages and e_ig:  # nothing worked (e.g. bad token): report Meta's error
        raise MetaError(e_acct["status"], e_acct["error"])
    business_pages, e_bpages = None, None
    if acct and acct.get("business_id"):
        business_pages, e_bpages = await _safe(mcp.call("ads_get_pages_for_business", {
            "advertiser_job": READ_JOB, "advertiser_request": "account health",
            "business_id": str(acct["business_id"])}))

    page_list, bpage_list, ig_list = _list(pages, "pages"), _list(business_pages, "pages"), \
        _list(ig, "instagram_accounts") or _list(ig, "ig_accounts") or _list(ig, "accounts")
    status = str((acct or {}).get("account_status", "")).upper()
    # The token can see Instagram accounts of other businesses too; only those connected to
    # one of this account's Pages count.
    page_ids = {str(p.get("page_id")) for p in page_list + bpage_list}
    for i in ig_list:
        i["id"] = str(i.get("id")) if i.get("id") is not None else None
        i["linked_to_account_page"] = str(i.get("page_id")) in page_ids
    linked_ig = [i for i in ig_list if i["linked_to_account_page"]]

    def check(key, label, ok, detail=None):
        return {"key": key, "label": label, "ok": ok, "detail": detail}

    checklist = [
        check("account_found", "Ad account is accessible", acct is not None if not e_acct else None,
              None if acct else "Not in this token's ad accounts" if not e_acct else e_acct),
        check("account_active", "Ad account is active",
              (status in ("ACTIVE", "1")) if acct else None, status or None),
        check("payment_method", "Payment method is set up",
              acct.get("has_payment_method") if acct and "has_payment_method" in acct else None),
        check("mcp_enabled", "Account can be used through Meta's Ads MCP",
              acct.get("is_ads_mcp_enabled") if acct and "is_ads_mcp_enabled" in acct else None),
        check("queryable", "Account stats can be read",
              acct.get("is_queryable") if acct and "is_queryable" in acct else None,
              (acct or {}).get("not_queryable_reason")),
        check("page", "A Facebook Page is available for ads",
              bool(page_list or bpage_list) if not (e_pages and e_bpages) else None,
              f"{len(page_list)} used by this account, {len(bpage_list)} owned by the business"),
        check("instagram", "An Instagram account is linked to the Page",
              bool(linked_ig) if not e_ig else None,
              ", ".join("@" + str(i.get("username")) for i in linked_ig) or "None linked to this account's Pages"),
    ]
    return {
        "account_id": account,
        "currency": (acct or {}).get("currency"),
        "currency_offset": (acct or {}).get("currency_offset"),
        "min_daily_budget": (acct or {}).get("min_daily_budget"),  # smallest currency unit
        "ready": all(c["ok"] for c in checklist if c["ok"] is not None)
                 and all(c["ok"] is not None for c in checklist),
        "checklist": checklist,
        "account": acct,
        "pages": page_list, "business_pages": bpage_list, "instagram_accounts": ig_list,
        "errors": {k: v for k, v in {"account": e_acct, "pages": e_pages, "business_pages": e_bpages,
                                     "instagram": e_ig}.items() if v} or None,
    }


# ------------------------------------------------------------------ issues
async def issues(mcp: MetaMCP, account: str, ids: list[str]) -> dict:
    """Problems Meta reports for these objects: staged validation errors and publish errors
    from the draft, plus delivery-blocking errors (disapproved, payment…) from ads_get_errors."""
    (drafts, e_d), (errors, e_e) = await asyncio.gather(
        _safe(_drafts(mcp, account, ids)),
        _safe(mcp.call("ads_get_errors", {**_common(account, READ_JOB), "entity_ids": ids})),
    )
    if e_d and e_e:
        raise MetaError(e_d["status"], e_d["error"])
    staged = []
    for d in drafts or []:
        errs, pub = d.get("active_errors"), d.get("publish_error")
        if errs or pub:
            staged.append({"id": d.get("ad_object_id") or d.get("id"),
                           "level": d.get("level") or d.get("object_type"),
                           "active_errors": errs, "publish_error": pub})
    errors = _decode(errors) if errors is not None else None
    delivery = next((v for k, v in (errors or {}).items() if isinstance(v, list)), []) \
        if isinstance(errors, dict) else []
    return {
        "account_id": account, "object_ids": ids,
        "has_issues": bool(staged or delivery),
        "draft_issues": staged,
        "delivery_errors": delivery,
        "raw": {"drafts": drafts, "errors": errors},
        "errors": {k: v for k, v in {"drafts": e_d, "ads_get_errors": e_e}.items() if v} or None,
    }
