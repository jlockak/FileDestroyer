"""
Backend Server entry point for the Live Update architecture.
This script is spawned as a subprocess by the UI Shell (main.py).
It receives the port to listen on via command line arguments.
"""

import sys
import logging
from werkzeug.serving import make_server
from src import web_app_api_handler
from src import logger_config

logger = logging.getLogger(__name__)

def main():
    if len(sys.argv) < 2:
        print("Usage: python backend_server.py <port>")
        sys.exit(1)
        
    try:
        port = int(sys.argv[1])
    except ValueError:
        print("Invalid port number.")
        sys.exit(1)
        
    logger.info("Starting Backend Server on port %d...", port)
    
    server = make_server('127.0.0.1', port, web_app_api_handler.app)
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Backend Server shutting down gracefully...")
        server.shutdown()
        server.server_close()

if __name__ == '__main__':
    main()
