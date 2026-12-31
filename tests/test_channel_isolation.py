import json
import os
import socket
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from teams_mcp.channel_fixture import EXPECTED, PATH, TOOL, channel_tool
from teams_mcp.rpc.server import create_mcp_app

ARGS = {"team_id": "T1"}


def page(tenant):
    return {"tenant": tenant, "value": [
        {"id": EXPECTED[tenant], "displayName": "Support", "token": "private"}
    ]}


def first(tenant):
    return {"tenant": tenant, "value": [], "@odata.nextLink":
            f"https://directory.invalid/v1.0{PATH}?$skiptoken={tenant}-page2"}


class Fake:
    def __init__(self, tenant):
        self.tenant = tenant
        self.post = AsyncMock(side_effect=AssertionError("posting forbidden"))
        self.requests = []

    async def get(self, path, *, params):
        assert path == PATH
        self.requests.append(params)
        if not params:
            return first(self.tenant)
        assert params == {"$skiptoken": self.tenant + "-page2"}
        return page(self.tenant)


@pytest.mark.parametrize("args", [{}, {"team_id": ""}, {"team_id": "T2"}, {**ARGS, "cursor": "A-page2"}])
async def test_invalid_args_before_graph(args):
    directory = Fake("A")
    tool = channel_tool(directory, tenant="A", current_tenant=lambda: "A")
    assert (await tool.handler(args))["isError"]
    assert directory.requests == []


@pytest.mark.parametrize("failure", ["revoked", "switch", "foreign", "channel", "loop", "origin", "team", "cursor"])
async def test_no_partial_success(failure):
    identity = ["A"]
    directory = Fake("A")

    async def response(path, *, params):
        if not params:
            initial = first("A")
            if failure == "switch":
                identity[0] = "B"
            for scenario, old, bad in [
                ("origin", "directory.invalid", "other.invalid"),
                ("team", "T1", "T2"),
                ("cursor", "A-page2", "B-page2"),
            ]:
                if scenario == failure:
                    initial["@odata.nextLink"] = initial["@odata.nextLink"].replace(old, bad)
            return initial
        if failure == "revoked":
            identity[0] = None
        if failure == "foreign":
            return page("B")
        if failure == "channel":
            return {**page("B"), "tenant": "A"}
        if failure == "loop":
            return first("A")
        return page("A")

    directory.get = AsyncMock(side_effect=response)
    tool = channel_tool(directory, tenant="A", current_tenant=lambda: identity[0])
    out = await tool.handler(ARGS)
    assert out["isError"] and "private" not in json.dumps(out)
    assert directory.get.await_count == (1 if failure in {"switch", "origin", "team", "cursor"} else 2)
    directory.post.assert_not_called()


async def test_alternating_native_apps_without_graph_or_tokens(monkeypatch):
    from teams_mcp.tools import tools_chat

    denied = Mock(side_effect=AssertionError("no connections or tokens"))
    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(tools_chat, "_get_store", denied)
    active = ["A"]
    bindings = {key: Fake(key) for key in ("A", "B")}
    tools = {key: channel_tool(client, tenant=key, current_tenant=lambda: active[0])
             for key, client in bindings.items()}
    for key in ("A", "B", "A"):
        active[0] = key
        legacy = AsyncMock()
        legacy.get.return_value = page(key)
        monkeypatch.setattr(tools_chat, "_get_graph", lambda: legacy)
        original = await tools_chat.tool_list_channels(ARGS)
        assert original["content"][0]["text"] == f"Channels (1):\n- {EXPECTED[key]} | Support"
        legacy.get.assert_awaited_once_with(PATH)
        legacy.post.assert_not_called()
        app = create_mcp_app("offline", [tools[key]])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fixture") as client:
            response = await client.post("/rpc", json={"id": 1, "method": "tools/list"})
            assert [x["name"] for x in response.json()["result"]] == [TOOL]
            response = await client.post("/rpc", json={
                "id": 2, "method": "tools/call", "params": {"name": TOOL, "arguments": ARGS},
            })
            result = response.json()["result"]
            assert json.loads(result["content"][0]["text"]) == {"member": True, "complete": True}
            assert all(x not in json.dumps(result) for x in ["A7", "B9", "Support", "private", "token"])
        other = "B" if key == "A" else "A"
        assert (await tools[other].handler(ARGS))["isError"]
    denied.assert_not_called()
    for key, n in [("A", 2), ("B", 1)]:
        assert bindings[key].requests == [{}, {"$skiptoken": key + "-page2"}] * n
        bindings[key].post.assert_not_called()


@pytest.mark.skipif(not os.getenv("MATRIXLAB_ROOT"), reason="requires paired test worktrees")
async def test_loopback_inspector_withdrawal(monkeypatch, tmp_path):
    from mcp.server.fastmcp import FastMCP
    from paired_inspector import inspect_locally

    monkeypatch.syspath_prepend(os.environ["MATRIXLAB_ROOT"])
    identity = ["A"]
    directory = Fake("A")
    profile = channel_tool(directory, tenant="A", current_tenant=lambda: identity[0])
    bridge = FastMCP("fixture", stateless_http=True, json_response=True)

    @bridge.tool(name=TOOL)
    async def check(team_id: str) -> dict[str, bool]:
        response = await profile.handler({"team_id": team_id})
        if response.get("isError"):
            raise ValueError("directory refused")
        return json.loads(response["content"][0]["text"])

    async with inspect_locally(bridge.streamable_http_app(), "/mcp", tmp_path) as ask:
        assert [x["name"] for x in (await ask("list_capabilities"))["tools"]] == [TOOL]
        out = await ask("invoke_tool_test", toolName=TOOL, arguments=ARGS)
        assert out["structuredContent"] == {"member": True, "complete": True}
        identity[0] = "B"
        assert (await ask("invoke_tool_test", toolName=TOOL, arguments=ARGS))["isError"]
    assert len(directory.requests) == 2
    directory.post.assert_not_called()
