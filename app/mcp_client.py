"""Thin async client for the Meta Ads MCP server (https://mcp.facebook.com/ads).

One MCP session per API request, authenticated with the caller's Meta access token.
"""

import asyncio
import json
import secrets
import string
from typing import Any

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

SERVER_URL = "https://mcp.facebook.com/ads"
USER_AGENT = "meta-ads-fastapi/0.1"  # facebook.com redirects the SDK's default UA


class MetaError(Exception):
    """An error from Meta, carrying an HTTP status for the API response."""

    def __init__(self, status_code: int, detail: Any):
        super().__init__(detail if isinstance(detail, str) else json.dumps(detail))
        self.status_code = status_code
        self.detail = detail


def conversation_id() -> str:
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20))


def _parse_tool_error(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text


def _unwrap(e: BaseException) -> BaseException:
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


class MetaMCP:
    """Usage: `async with MetaMCP(token) as mcp: await mcp.call("tool", {...})`.

    Connects lazily on the first call, so requests rejected by validation never reach Meta.
    """

    def __init__(self, token: str):
        self._token = token
        self._session: ClientSession | None = None
        self._stack = None
        self._http_error: dict = {}
        self._connect_lock = asyncio.Lock()
        self.conversation_id = conversation_id()

    async def __aenter__(self) -> "MetaMCP":
        return self

    async def _connect(self) -> None:
        from contextlib import AsyncExitStack

        async def set_ua(request):
            request.headers["User-Agent"] = USER_AGENT

        async def record_error(response):
            # The SDK reports HTTP failures as a generic error; keep the first real one.
            if (response.status_code >= 400 and response.request.method == "POST"
                    and not self._http_error):
                await response.aread()
                self._http_error.update(status=response.status_code, body=response.text[:1000])

        self._stack = AsyncExitStack()
        try:
            http = await self._stack.enter_async_context(httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {self._token}"},
                event_hooks={"request": [set_ua], "response": [record_error]},
                timeout=120,
            ))
            read, write = await self._stack.enter_async_context(streamable_http_client(
                SERVER_URL,
                http_client=http,
                terminate_on_close=False,  # Meta rejects the session DELETE
                max_sse_event_size=64 * 1024 * 1024,  # responses exceed the 1 MB default
            ))
            self._session = await self._stack.enter_async_context(ClientSession(read, write))
            await self._session.initialize()
        except BaseException as e:
            stack, self._stack, self._session = self._stack, None, None
            try:
                await stack.aclose()
            except BaseException:
                pass
            raise self._translate(e) from e

    async def __aexit__(self, *exc) -> None:
        if self._stack is None:
            return
        try:
            await self._stack.aclose()
        except BaseException:
            pass  # closing errors never matter more than the request's result

    def _translate(self, e: BaseException) -> BaseException:
        root = _unwrap(e)
        if isinstance(root, MetaError):
            return root
        if self._http_error:
            status = self._http_error["status"]
            return MetaError(401 if status == 401 else 502,
                             {"meta_http_status": status, "body": _parse_tool_error(self._http_error["body"])})
        return MetaError(502, f"{type(root).__name__}: {root}")

    async def call(self, tool: str, args: dict) -> dict:
        """Call a Meta Ads tool. Adds client_conversation_id; drops None values."""
        payload = {k: v for k, v in args.items() if v is not None}
        payload["client_conversation_id"] = self.conversation_id
        async with self._connect_lock:  # parallel calls share one session
            if self._session is None:
                await self._connect()
        try:
            result = await self._session.call_tool(tool, payload)
        except BaseException as e:
            raise self._translate(e) from e
        text = "".join(c.text for c in result.content if getattr(c, "type", "") == "text")
        if result.is_error:
            raise MetaError(400, {"tool": tool, "error": _parse_tool_error(text) or "tool error"})
        if result.structured_content:
            return result.structured_content
        parsed = _parse_tool_error(text)
        return parsed if isinstance(parsed, dict) else {"result": parsed}
