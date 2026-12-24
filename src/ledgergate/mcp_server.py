"""stdio MCP server. The operator picks the role with LEDGERGATE_ROLE; the model cannot."""

import os
import sys
from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from . import service, store


def build(role: str) -> MCPServer:
    """A server exposing only the tools ``role`` may use (read_audit_log stays web/CLI only)."""
    if role not in service.ROLE_TOOLS:
        raise ValueError(f"LEDGERGATE_ROLE must be one of {', '.join(service.ROLE_TOOLS)}")
    server = MCPServer("LedgerGate", instructions=service.UNTRUSTED_NOTE)

    def run(tool: str, **args) -> dict[str, Any]:
        args = {k: v for k, v in args.items() if v is not None}
        return service.call(role, tool, args, "mcp")

    def who_owes_us(limit: int = 20) -> dict[str, Any]:
        """Customers with unpaid invoices, largest outstanding amount first."""
        return run("who_owes_us", limit=limit)

    def search_payments(
        counterparty: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search payments by counterparty name fragment, amount range and ISO date range."""
        return run(
            "search_payments",
            counterparty=counterparty,
            min_amount=min_amount,
            max_amount=max_amount,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )

    def suspicious_payments(min_score: float = 0.0, limit: int = 20) -> dict[str, Any]:
        """Payments flagged by the anomaly detector, newest first, with reasons."""
        return run("suspicious_payments", min_score=min_score, limit=limit)

    def bank_change_history(vendor: str) -> dict[str, Any]:
        """Every bank account reference a vendor has been paid to (exact vendor name)."""
        return run("bank_change_history", vendor=vendor)

    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    for tool in (who_owes_us, search_payments, suspicious_payments, bank_change_history):
        if tool.__name__ in service.ROLE_TOOLS[role]:
            server.add_tool(tool, annotations=read_only)
    return server


def main() -> None:
    try:
        server = build(os.environ.get("LEDGERGATE_ROLE", ""))
        store.open_ledger().close()
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
    server.run()


if __name__ == "__main__":
    main()
