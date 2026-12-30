"""Start only the loopback HTTPS listener, without URLs in access logs."""

import uvicorn
from .providers import root, APP_HOST, APP_PORT

if __name__ == "__main__":
    uvicorn.run(
        "wamith_access.api:app",
        host=APP_HOST,
        port=APP_PORT,
        access_log=False,
        # Bound idle client drain within the independent service stop deadline.
        timeout_graceful_shutdown=5,
        proxy_headers=False,
        ssl_keyfile=str(root() / "app.key"),
        ssl_certfile=str(root() / "app.crt"),
    )
