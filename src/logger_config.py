"""
Centralized logging configuration for File Destroyer.

Sets up a dual-output logging system that streams logs to standard output
during development and securely writes to a size-rotated log file (`app.log`)
in the user's AppData directory for production diagnostics.
"""

import os
import logging
from logging.handlers import RotatingFileHandler

def setup_logging():
    """
    Configures the root logger to output to both the console and a rotating file.
    
    The log file is placed in the user's AppData directory (or equivalent).
    Logs will rotate at 5MB, keeping up to 3 backup files.
    """
    app_data = os.environ.get("APPDATA", os.path.expanduser("~"))
    log_dir = os.path.join(app_data, "FileDestroyer")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "app.log")

    logger = logging.getLogger()
    # Prevent adding handlers multiple times if called again
    if logger.hasHandlers():
        logger.handlers.clear()
        
    logger.setLevel(logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # 1. Console Handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # 2. Rotating File Handler (Max 5MB per file, keep 3 backups)
    file_handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger

# Call setup_logging when the module is imported to ensure the root logger is ready
setup_logging()
