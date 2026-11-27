import os
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .mcp_client import MetaMCP

bearer = HTTPBearer(auto_error=False,
                    description="Meta access token. Optional when META_ACCESS_TOKEN is set in server/.env")


def env_token() -> str:
    return os.environ.get("META_ACCESS_TOKEN", "").strip()


async def get_mcp(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> AsyncIterator[MetaMCP]:
    """One MCP session per request, using the request's token or the one in server/.env."""
    token = (creds.credentials.strip() if creds else "") or env_token()
    if not token:
        raise HTTPException(401, "No access token: send Authorization: Bearer <token> "
                                 "or set META_ACCESS_TOKEN in server/.env")
    async with MetaMCP(token) as mcp:
        yield mcp


def account_id(account_id: str = Path(..., description="Ad account ID, with or without act_")) -> str:
    return account_id.strip().removeprefix("act_")
