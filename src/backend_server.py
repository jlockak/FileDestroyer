"""
Backend Server entry point for the Live Update architecture.
This script is spawned as a subprocess by the UI Shell (main.py).
It receives the port to listen on via command line arguments.
"""

import sys
import os
import time
import threading
import logging
from werkzeug.serving import make_server
from src import web_app_api_handler

logger = logging.getLogger(__name__)

# Track the last heartbeat globally so web_app_api_handler can update it
LAST_HEARTBEAT = time.time()

def update_heartbeat():
    """Called by the API handler to refresh the heartbeat."""
    global LAST_HEARTBEAT
    LAST_HEARTBEAT = time.time()

def heartbeat_monitor(server):
    """Monitors the heartbeat and shuts down if it times out."""
    # Give the browser some time to initially open and load the page
    time.sleep(10)
    while True:
        time.sleep(1)
        # If no heartbeat for 10 seconds, shut down
        if time.time() - LAST_HEARTBEAT > 10:
            logger.info("Heartbeat timeout! Shutting down backend...")
            os._exit(0)

def main():
    """Main function."""
    if len(sys.argv) < 2:
        print("Usage: python backend_server.py <port> [--fallback]")
        sys.exit(1)

    try:
        port = int(sys.argv[1])
    except ValueError:
        print("Invalid port number.")
        sys.exit(1)

    is_fallback = "--fallback" in sys.argv

    logger.info("Starting Backend Server on port %d... (Fallback: %s)", port, is_fallback)

    # Pass a reference so the API handler can update the heartbeat
    web_app_api_handler.update_heartbeat = update_heartbeat

    server = make_server('127.0.0.1', port, web_app_api_handler.app)

    if is_fallback:
        t = threading.Thread(target=heartbeat_monitor, args=(server,), daemon=True)
        t.start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Backend Server shutting down gracefully...")
        server.shutdown()
        server.server_close()

if __name__ == '__main__':
    main()
