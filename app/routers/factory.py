"""Builds the same CRUD + publish routes for campaigns, ad sets and ads."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel

from .. import meta_service as svc
from ..deps import account_id, get_mcp
from ..mcp_client import MetaMCP
from ..schemas import DuplicateRequest, PublishRequest, ToggleRequest


def build_router(*, entity: svc.EntityType, path: str, tag: str,
                 create_model: type[BaseModel], update_model: type[BaseModel],
                 create_fn, fields_fn) -> APIRouter:
    router = APIRouter(prefix=f"/api/accounts/{{account_id}}/{path}", tags=[tag])

    @router.get("", summary=f"List {tag.lower()}")
    async def list_(state: Literal["live", "draft"] = "live",
                    limit: int | None = Query(None, ge=1, le=500),
                    acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        return await svc.list_entities(mcp, acct, entity, state, limit)

    @router.get("/{entity_id}", summary=f"Get one ({entity})")
    async def get_(entity_id: str, state: Literal["live", "draft"] = "live",
                   acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        return await svc.list_entities(mcp, acct, entity, state, None, ids=[entity_id])

    @router.post("", status_code=status.HTTP_201_CREATED, summary=f"Create ({entity}, staged as draft)")
    async def create(body: create_model, acct: str = Depends(account_id),  # type: ignore[valid-type]
                     mcp: MetaMCP = Depends(get_mcp)):
        return await create_fn(mcp, acct, body)

    @router.patch("/{entity_id}", summary=f"Update ({entity})")
    async def update(entity_id: str, body: update_model,  # type: ignore[valid-type]
                     acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        return await svc.update_entity(mcp, acct, entity, entity_id, fields_fn(body))

    @router.delete("/{entity_id}", summary=f"Delete ({entity})")
    async def delete(entity_id: str,
                     draft: bool = Query(False, description="Discard an unpublished draft instead of deleting a published object"),
                     confirmation_token: str | None = Query(None, description="Draft discard: token from the preview call"),
                     acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        """Published objects: permanently deleted (status=DELETED).

        Drafts (`draft=true`): first call returns a preview and a `confirmation_token`;
        call again with that token to actually discard.
        """
        if draft:
            return await svc.discard_draft(mcp, acct, entity, entity_id, confirmation_token)
        return await svc.delete_entity(mcp, acct, entity, entity_id)

    @router.post("/{entity_id}/publish", summary=f"Publish ({entity})")
    async def publish(entity_id: str, body: PublishRequest = PublishRequest(),
                      acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        """Publish staged changes. `activate=true` also turns it on (starts spending)."""
        return await svc.publish(mcp, acct, entity, entity_id, body.activate)

    @router.post("/{entity_id}/toggle", summary=f"Turn on / off ({entity})")
    async def toggle(entity_id: str, body: ToggleRequest,
                     acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        """`on=false` pauses it right away. `on=true` sets it ACTIVE (it can start spending);
        an ad set or ad only delivers when its parents are also on."""
        return await svc.set_running(mcp, acct, entity, entity_id, body.on)

    @router.post("/{entity_id}/duplicate", status_code=status.HTTP_201_CREATED,
                 summary=f"Duplicate ({entity})")
    async def duplicate(entity_id: str, body: DuplicateRequest = DuplicateRequest(),
                        acct: str = Depends(account_id), mcp: MetaMCP = Depends(get_mcp)):
        """Copies stay under the same parent and are staged as drafts (publish to run them).
        A campaign copy includes all its ad sets and ads; an ad set copy includes its ads."""
        return await svc.duplicate(mcp, acct, entity, entity_id, body.copies, body.name)

    return router
