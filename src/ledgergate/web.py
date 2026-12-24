"""FastAPI app: a static page plus one authenticated endpoint per tool call."""

import hmac
import os
from pathlib import Path
from typing import Annotated

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import service

STATIC = Path(__file__).parent / "static"
MIN_TOKEN_LENGTH = 16
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

app = FastAPI(title="LedgerGate", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    # shortcut: trusts Content-Length; put a proxy body limit in front for hostile traffic.
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdigit() or int(length) > 4096:
            return JSONResponse({"detail": "request body too large"}, 413, HEADERS)
    response = await call_next(request)
    response.headers.update(HEADERS)
    return response


def current_role(authorization: str = Header("")) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer":
        for role in service.ROLE_TOOLS:
            expected = os.environ.get(f"LEDGERGATE_TOKEN_{role.upper()}", "")
            if len(expected) >= MIN_TOKEN_LENGTH and hmac.compare_digest(
                token.encode(), expected.encode()
            ):
                return role
    raise HTTPException(401, "missing or invalid token", {"WWW-Authenticate": "Bearer"})


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/app.js")
def script() -> FileResponse:
    return FileResponse(STATIC / "app.js", media_type="text/javascript")


@app.get("/style.css")
def style() -> FileResponse:
    return FileResponse(STATIC / "style.css")


@app.get("/favicon.svg")
def favicon() -> FileResponse:
    return FileResponse(STATIC / "favicon.svg")


app.mount("/fonts", StaticFiles(directory=STATIC / "fonts"))


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/me")
def me(role: Annotated[str, Depends(current_role)]) -> dict:
    return {"role": role, "tools": service.ROLE_TOOLS[role]}


@app.post("/api/tools/{tool}")
def run_tool(
    tool: str, args: Annotated[dict, Body()], role: Annotated[str, Depends(current_role)]
) -> dict:
    try:
        return service.call(role, tool, args, "web")
    except service.Denied as error:
        raise HTTPException(403, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@app.post("/api/audit/verify")
def verify_audit(role: Annotated[str, Depends(current_role)]) -> dict:
    try:
        return service.verify_audit_chain(role, "web")
    except service.Denied as error:
        raise HTTPException(403, str(error)) from None
