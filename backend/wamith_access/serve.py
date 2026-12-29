"""Start only the loopback HTTPS listener, without URLs in access logs."""

import uvicorn
from .providers import root

if __name__ == "__main__":
    uvicorn.run(
        "wamith_access.api:app",
        host="127.0.0.1",
        port=8543,
        access_log=False,
        proxy_headers=False,
        ssl_keyfile=str(root() / "app.key"),
        ssl_certfile=str(root() / "app.crt"),
    )
