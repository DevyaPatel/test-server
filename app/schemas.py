"""Request bodies. Money fields are in normal currency units (e.g. rupees);
the service multiplies by `currency_offset` (100 for INR/USD) for Meta."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Objective = Literal["OUTCOME_SALES", "OUTCOME_TRAFFIC", "OUTCOME_AWARENESS",
                    "OUTCOME_ENGAGEMENT", "OUTCOME_LEADS", "OUTCOME_APP_PROMOTION"]
EditableStatus = Literal["PAUSED", "ARCHIVED"]


class Money(BaseModel):
    currency_offset: int = Field(100, ge=1, description="Smallest units per currency unit")


# ------------------------------------------------------------------ campaigns
class CampaignCreate(Money):
    name: str
    objective: Objective = "OUTCOME_SALES"
    buying_type: Literal["AUCTION", "RESERVED"] = "AUCTION"
    daily_budget: float | None = Field(None, gt=0, description="CBO daily budget")
    lifetime_budget: float | None = Field(None, gt=0, description="CBO lifetime budget (needs stop_time)")
    bid_strategy: str | None = "LOWEST_COST_WITHOUT_CAP"
    special_ad_categories: list[str] = []
    start_time: str | None = None
    stop_time: str | None = None


class CampaignUpdate(Money):
    name: str | None = None
    status: EditableStatus | None = None
    daily_budget: float | None = Field(None, gt=0)
    lifetime_budget: float | None = Field(None, gt=0)
    bid_strategy: str | None = None
    start_time: str | None = None
    stop_time: str | None = None


# ------------------------------------------------------------------ ad sets
class Targeting(BaseModel):
    countries: list[str] = ["IN"]
    # Never under-18s, though Meta allows 13 in most countries.
    age_min: int = Field(18, ge=18, le=65)
    age_range: tuple[Annotated[int, Field(ge=18, le=65)], Annotated[int, Field(ge=18, le=65)]] | None = Field(
        None, description="Advantage+ audience suggestion, e.g. [18, 44]")

    @model_validator(mode="after")
    def _range_fits(self):
        if self.age_range:
            low, high = self.age_range
            if low > high:
                raise ValueError("age_range: the top age must be at least the bottom age")
            if low < self.age_min:
                raise ValueError("age_range can't start below age_min")
        return self


class AdSetCreate(Money):
    campaign_id: str
    name: str
    optimization_goal: str = "LINK_CLICKS"
    billing_event: str = "IMPRESSIONS"
    destination_type: str | None = None
    promoted_object: dict | None = None
    targeting: Targeting = Targeting()
    daily_budget: float | None = Field(None, gt=0, description="Only when the campaign has no budget (ABO)")
    lifetime_budget: float | None = Field(None, gt=0)
    bid_strategy: str | None = None
    start_time: str | None = None
    end_time: str | None = None


class AdSetUpdate(Money):
    name: str | None = None
    status: EditableStatus | None = None
    daily_budget: float | None = Field(None, gt=0)
    lifetime_budget: float | None = Field(None, gt=0)
    targeting: Targeting | None = None
    start_time: str | None = None
    end_time: str | None = None


# ------------------------------------------------------------------ ads
class CarouselCard(BaseModel):
    image_url: str | None = None
    image_hash: str | None = None
    video_id: str | None = Field(None, description="Makes it a video card; image optional (thumbnail)")
    link: str | None = Field(None, description="Falls back to the creative's link_url")
    headline: str | None = None
    description: str | None = None
    call_to_action_type: str | None = None


class CreativeSpec(BaseModel):
    """Single-image creative (image_hash or image_url), single-video creative
    (video_url to upload, or video_id already in the account; thumbnail_url = cover image),
    or carousel (cards)."""
    page_id: str
    instagram_user_id: str | None = None
    image_hash: str | None = None
    image_url: str | None = None
    video_url: str | None = Field(None, description="Public MP4/MOV URL; uploaded to the ad account")
    video_id: str | None = Field(None, description="A video already in the ad account (skips the upload)")
    thumbnail_url: str | None = Field(None, description="Video cover image; Meta's default frame if empty")
    cards: list[CarouselCard] | None = Field(None, description="2-10 cards make a carousel ad")
    link_url: str
    message: str
    headline: str
    description: str | None = None
    call_to_action_type: str = "SHOP_NOW"
    url_tags: str | None = None


class AdCreate(BaseModel):
    ad_set_id: str
    name: str
    creative_id: str | None = Field(None, description="Reuse an existing creative...")
    creative: CreativeSpec | None = Field(None, description="...or build a new single-image one")


class AdUpdate(BaseModel):
    name: str | None = None
    status: EditableStatus | None = None
    creative_id: str | None = Field(None, description="Swap creative (unpublished/draft ads only)")


# ------------------------------------------------------------------ shared
class PublishRequest(BaseModel):
    activate: bool = Field(False, description="Also turn it on (starts spending)")


class ToggleRequest(BaseModel):
    on: bool = Field(..., description="true = turn on (ACTIVE, can spend), false = turn off (PAUSED)")


class DuplicateRequest(BaseModel):
    copies: int = Field(1, ge=1, le=50, description="How many copies to make")
    name: str | None = Field(None, description="Exact name for the copy (only when making 1 copy)")
