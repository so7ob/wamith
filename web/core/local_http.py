"""Keep scripts and document network requests on the local studio origin."""

from starlette.datastructures import MutableHeaders


class LocalDocumentPolicy:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def local_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if headers.get("content-type", "").startswith("text/html"):
                    headers["Content-Security-Policy"] = (
                        "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; "
                        "connect-src 'self' ws://127.0.0.1:*; "
                        "font-src 'self' data:; style-src 'self' 'unsafe-inline'"
                    )
            await send(message)

        await self.app(scope, receive, local_headers)
