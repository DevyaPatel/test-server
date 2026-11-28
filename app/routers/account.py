"""Account-level read routes: overview, trend, health, issues."""

from fastapi import APIRouter, Depends, Query

from .. import account_service as svc
from ..deps import account_id, get_mcp
from ..mcp_client import MetaError, MetaMCP

router = APIRouter(prefix="/api/accounts/{account_id}", tags=["Account"])


def _ids(raw: str | None) -> list[str] | None:
    ids = [i.strip() for i in (raw or "").split(",") if i.strip()]
    if any(not i.isdigit() for i in ids):
        raise MetaError(422, "IDs must be numeric, separated by commas.")
    return ids or None


@router.get("/overview", summary="Campaigns, ad sets, ads with stats, budgets, parent IDs + drafts")
async def overview(date_preset: svc.DatePreset = "maximum",
                   acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """Calls ads_get_ad_entities once per level (campaign, adset, ad) with stats for
    `date_preset`, plus once with object_state=draft. Money values come as {value, unit}.
    If one of the four reads fails the others are still returned and `errors` says which."""
    return await svc.overview(mcp, acct, date_preset)


@router.get("/trend", summary="Daily numbers per campaign, ad set or ad")
async def trend(level: svc.Level = "campaign",
                date_preset: svc.DatePreset | None = Query(None, description="Default last_30d"),
                since: str | None = Query(None, description="YYYY-MM-DD; use with until instead of date_preset"),
                until: str | None = Query(None, description="YYYY-MM-DD"),
                ids: str | None = Query(None, description="Comma-separated IDs of that level to limit to"),
                acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """One row per entity per day (ads_get_ad_entities with time_increment=1). Rows carry
    date_start / date_stop with spend, impressions, reach, clicks, ctr, cpc, cpm, results."""
    return await svc.trend(mcp, acct, level, date_preset, since, until, _ids(ids))


@router.get("/performance", summary="Whole-account spend, purchases and purchase value")
async def performance(date_preset: svc.DatePreset = "last_90d",
                      acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """One ads_get_ad_entities read at level ad_account: `spend` and `purchase_value` in normal
    currency units, `purchases` a count. `purchases` / `purchase_value` are null when Meta
    attributed none (or the account has no Pixel)."""
    return await svc.performance(mcp, acct, date_preset)


@router.get("/health", summary="Account status, payment method, Page and Instagram access")
async def health(acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """`checklist` items have ok = true / false / null (null: Meta didn't say or the read failed)."""
    return await svc.health(mcp, acct)


@router.get("/issues", summary="Meta's review and publish problems for given objects")
async def issues(object_ids: str = Query(..., description="Comma-separated campaign / ad set / ad IDs"),
                 acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """`draft_issues`: active_errors and publish_error from the draft.
    `delivery_errors`: delivery-blocking errors from ads_get_errors (disapproved, payment…)."""
    return await svc.issues(mcp, acct, _ids(object_ids))
