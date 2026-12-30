"""Entry point: python -m reliable_webhook_gateway"""
from __future__ import annotations

import logging
import signal
import sys

from .config import config_from_env
from .observability import log_event
from .server import Gateway, serve


def main() -> int:
    try:
        config = config_from_env()
    except (ValueError, OSError) as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    gateway = Gateway(config)
    server = serve(gateway)
    gateway.start_worker()
    log_event(gateway.logger, logging.INFO, "gateway_started",
              host=config.host, port=server.server_address[1],
              sources=sorted(config.routes), db_path=config.db_path)

    def _shutdown(signum: int, _frame: object) -> None:
        log_event(gateway.logger, logging.INFO, "gateway_stopping", signal=signum)
        # shutdown() must run off the serving thread.
        import threading

        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    try:
        server.serve_forever()
    finally:
        gateway.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
