"""Meta Ads API: campaigns, ad sets and ads over the Meta Ads MCP server.

Run from the `server` folder:
    uvicorn app.main:app --reload --port 8000
API docs: http://127.0.0.1:8000/docs   Test pages: http://127.0.0.1:8000/
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")  # server/.env, before anything reads it

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .deps import env_token
from .mcp_client import MetaError
from .routers import account, ad_media, ads, adsets, campaigns

app = FastAPI(
    title="Meta Ads API",
    version="0.1.0",
    description="Create, update, delete and publish campaigns, ad sets and ads through the "
                "Meta Ads MCP server. New objects are staged as drafts until published. "
                "Authenticate with `Authorization: Bearer <Meta access token>`.",
)

for router in (campaigns, adsets, ads, ad_media, account.router):
    app.include_router(router)


@app.exception_handler(MetaError)
async def meta_error_handler(_: Request, exc: MetaError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


@app.get("/health", tags=["Meta"])
async def health() -> dict:
    return {"status": "ok"}


@app.get("/api/config", tags=["Meta"], summary="What server/.env provides")
async def config() -> dict:
    """Never returns the token itself, only whether one is set."""
    return {"token_configured": bool(env_token()),
            "default_account_id": os.environ.get("META_AD_ACCOUNT_ID", "").strip() or None}


STATIC = Path(__file__).resolve().parent.parent / "static"
app.mount("/pages", StaticFiles(directory=STATIC, html=True), name="pages")


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/pages/")
