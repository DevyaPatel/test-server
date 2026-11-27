from .. import meta_service as svc
from ..schemas import AdCreate, AdSetCreate, AdSetUpdate, AdUpdate, CampaignCreate, CampaignUpdate
from .ad_media import router as ad_media
from .factory import build_router

campaigns = build_router(entity="campaign", path="campaigns", tag="Campaigns",
                         create_model=CampaignCreate, update_model=CampaignUpdate,
                         create_fn=svc.create_campaign, fields_fn=svc.campaign_fields)

adsets = build_router(entity="ad_set", path="adsets", tag="Ad sets",
                      create_model=AdSetCreate, update_model=AdSetUpdate,
                      create_fn=svc.create_ad_set, fields_fn=svc.ad_set_fields)

ads = build_router(entity="ad", path="ads", tag="Ads",
                   create_model=AdCreate, update_model=AdUpdate,
                   create_fn=svc.create_ad, fields_fn=svc.ad_fields)
