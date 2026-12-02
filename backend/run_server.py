"""
Dual HTTP (:8000 for laptop localhost) + HTTPS (:8443 for mobile phone mic/WebRTC) launcher.
Both protocols run inside one shared process and share the same ConnectionManager & SQLite DB.
"""

import asyncio
import logging
import uvicorn

from app.net_tls import ensure_local_tls_cert, get_lan_ips
from app.main import app

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("smp_launcher")


async def serve_both():
    cert_file, key_file = ensure_local_tls_cert()
    ips = get_lan_ips()
    primary_ip = ips[0] if ips else "127.0.0.1"

    cfg_http = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
    cfg_https = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=8443,
        ssl_certfile=cert_file,
        ssl_keyfile=key_file,
        log_level="info",
    )

    srv_http = uvicorn.Server(cfg_http)
    srv_https = uvicorn.Server(cfg_https)

    logger.info(f"Ноутбук (Диспетчер): http://localhost:8000")
    logger.info(f"Телефон (Заявитель): https://{primary_ip}:8443/caller")

    await asyncio.gather(srv_http.serve(), srv_https.serve())


if __name__ == "__main__":
    asyncio.run(serve_both())
