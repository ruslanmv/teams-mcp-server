"""Explicit, read-only synthetic channel discovery. No Graph or token store imports."""

import asyncio
import json
from collections.abc import Callable
from typing import Protocol

from .rpc.types import Json, ToolDef, error_content, text_content

TOOL = "teams.channels.list"
PATH = "/teams/T1/channels"
EXPECTED = {"A": "A7", "B": "B9"}


class Directory(Protocol):
    tenant: str

    async def get(self, path: str, *, params: dict[str, str]) -> Json: ...


def channel_tool(
    directory: Directory, *, tenant: str, current_tenant: Callable[[], str | None]
) -> ToolDef:
    """Bind the simulated identity at registration. Never follow a returned URL."""
    if tenant not in EXPECTED or directory.tenant != tenant:
        raise ValueError("directory scope mismatch")

    def authorized() -> bool:
        return current_tenant() == directory.tenant == tenant

    async def channels(args: Json) -> Json:
        if args != {"team_id": "T1"}:
            return {**error_content("approved team required"), "isError": True}
        params: dict[str, str] = {}
        matched = False
        # The next link is data to compare. Only a fixed relative path reaches get().
        cursor = tenant + "-page2"
        allowed = f"https://directory.invalid/v1.0{PATH}?$skiptoken={cursor}"
        try:
            async with asyncio.timeout(1):
                for page in range(2):
                    if not authorized():
                        break
                    data = await directory.get(PATH, params=params)
                    if not authorized() or data.get("tenant") != tenant:
                        break
                    items = data["value"]
                    if not isinstance(items, list) or len(items) > 2:
                        break
                    for row in items:
                        if (row["id"] != EXPECTED[tenant] or row["displayName"] != "Support"
                                or matched):
                            raise ValueError("unexpected fixture channel")
                        matched = True
                    if "@odata.nextLink" not in data:
                        return text_content(json.dumps({"member": matched, "complete": True}))
                    if page or data["@odata.nextLink"] != allowed:
                        break
                    params = {"$skiptoken": cursor}
        except Exception:
            # Never include the page, credentials or provider error in evidence.
            pass
        return {**error_content("incomplete or unauthorized channel read"), "isError": True}

    return ToolDef(
        name=TOOL,
        description="Check membership in a synthetic tenant.",
        input_schema={
            "type": "object", "properties": {"team_id": {"type": "string", "const": "T1"}},
            "required": ["team_id"], "additionalProperties": False,
        },
        handler=channels,
    )
