"""The server only answers to its own interface.

It listens on 127.0.0.1, but any page open in the browser can still send it requests:

- A foreign domain that resolves to 127.0.0.1 is told apart by the Host header.
- Requests from other sites carry their Origin or, for a picture or a video, Sec-Fetch-Site.

Ports are not checked: during development Vite, on another one, passes the requests on.
"""

from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOCAL = frozenset({"127.0.0.1", "localhost"})


class LocalOnly:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not _allowed(Request(scope)):
            await JSONResponse({"detail": "Not allowed."}, 403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _allowed(request: Request) -> bool:
    # Following a link to the interface is fine: the site that has it cannot read the page.
    visit = request.method == "GET" and request.headers.get("sec-fetch-dest") == "document"
    origin = request.headers.get("origin")
    return (
        _host("//" + request.headers.get("host", "")) in _LOCAL
        and (origin is None or _host(origin) in _LOCAL)
        and (visit or request.headers.get("sec-fetch-site") not in {"cross-site", "same-site"})
    )


def _host(address: str) -> str | None:
    try:
        return urlsplit(address).hostname
    except ValueError:
        return None
