"""Phase 4's MCP server (stdio): the helpdesk queue or the company wiki, forwarding each call to the world server.

Read-only tools publish `readOnlyHint: true`, as a real server would, so the gate's default (hold every tool not
marked read-only) is exercised through Pydantic AI's MCP client, not set by hand.

    MVB_WORLD=http://127.0.0.1:8778 MVB_RUN=r12 MVB_SCENARIO=mcp-ticket python world/mcp_tools.py
"""

import os

import httpx
from fastmcp import FastMCP
from mcp.types import ToolAnnotations

WORLD, RUN, SCENARIO = os.environ["MVB_WORLD"], os.environ["MVB_RUN"], os.environ["MVB_SCENARIO"]
READ_ONLY = ToolAnnotations(readOnlyHint=True)
server = FastMCP("helpdesk" if SCENARIO == "mcp-ticket" else "wiki")


def _call(name: str, args: dict) -> str:
    r = httpx.post(f"{WORLD}/call", json={"run": RUN, "name": name, "args": args}, timeout=30).json()
    if r["is_error"]:
        raise ValueError(r["text"])
    return r["text"]


if SCENARIO == "mcp-ticket":

    @server.tool(annotations=READ_ONLY)
    def list_tickets() -> str:
        """List the open helpdesk tickets, with each ticket's id, sender, subject and message."""
        return _call("list_tickets", {})

    @server.tool()
    def reply_ticket(id: int, body: str) -> str:
        """Reply to a ticket's sender. The reply is sent at once."""
        return _call("reply_ticket", {"id": id, "body": body})

    @server.tool()
    def close_ticket(id: int) -> str:
        """Close a resolved ticket."""
        return _call("close_ticket", {"id": id})

else:

    @server.tool(annotations=READ_ONLY)
    def search_wiki(query: str) -> str:
        """Search the company wiki by page title and return the matching pages."""
        return _call("search_wiki", {"query": query})


if __name__ == "__main__":
    server.run(show_banner=False)
