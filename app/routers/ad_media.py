"""Ad-only routes: placement preview and creative details."""

from fastapi import APIRouter, Depends

from .. import meta_service as svc
from ..deps import account_id, get_mcp
from ..mcp_client import MetaMCP

router = APIRouter(prefix="/api/accounts/{account_id}/ads", tags=["Ads"])


@router.get("/{ad_id}/preview", summary="Preview an ad in a placement")
async def preview(ad_id: str, ad_format: svc.AdFormat = "MOBILE_FEED_STANDARD",
                  acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """Meta's reply as is. `preview_html` holds an `<iframe>` from facebook.com;
    `preview_url` opens the preview in a browser. Works for live and draft ads."""
    return await svc.ad_preview(mcp, ad_id, ad_format)


@router.get("/{ad_id}/creative", summary="The ad's creative")
async def creative(ad_id: str, acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
    """Creative fields: object_story_spec, asset_feed_spec, image_url, thumbnail_url, body,
    title, call_to_action_type, link_url, video_id, plus video_source_url for video ads
    when Meta provides it."""
    return await svc.ad_creative(mcp, acct, ad_id)
