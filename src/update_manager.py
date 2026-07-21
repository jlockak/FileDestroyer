"""
Module for orchestrating the application's self-update lifecycle.

Handles the complex, multi-stage update process which includes querying the remote
release server, downloading the update payload securely, extracting the payload,
and spawning OS-specific batch scripts to overwrite the running application
before automatically restarting it.
"""

import os
import json
import shutil
import threading
import tempfile
import logging
from src import os_utils

logger = logging.getLogger(__name__)

class UpdateManager:
    """Orchestrates the background auto-update process."""

    def __init__(self, config_file: str):
        self.config_file = config_file
        self.state = "idle"
        self.message = ""
        self.dest_file = None
        self._thread = None

    def get_state(self):
        """Returns the current state and message."""
        return {"state": self.state, "message": self.message, "dest_file": getattr(self, "dest_file", None)}

    def start_update(self):
        """Initiates the background update process."""
        if self._thread and self._thread.is_alive():
            logger.warning("Update process is already running.")
            return

        self.state = "starting"
        self.message = "Starting update process..."

        self._thread = threading.Thread(target=self._perform_update, daemon=True)
        self._thread.start()

    def _get_update_config(self) -> tuple[str, dict] | tuple[None, None]:
        """Reads the configuration and update info."""
        config = {}
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    config = json.load(f)
            except (OSError, json.JSONDecodeError):
                pass

        upath = config.get("update_path", "")
        if not upath or not os.path.exists(upath):
            self.state = "error"
            self.message = "Invalid update path."
            logger.error(self.message)
            return None, None

        info_file = os.path.join(upath, "update_info.json")
        if not os.path.exists(info_file):
            self.state = "error"
            self.message = "update_info.json not found."
            logger.error(self.message)
            return None, None

        try:
            with open(info_file, "r", encoding="utf-8") as u_file:
                u_info = json.load(u_file)
            return upath, u_info
        except (OSError, json.JSONDecodeError) as e:
            self.state = "error"
            self.message = f"Failed to read update_info.json: {e}"
            logger.error(self.message)
            return None, None

    def _download_with_progress(self, src: str, dst: str):
        """Downloads a file in chunks and updates progress."""
        total_size = os.path.getsize(src)
        copied = 0
        with open(src, "rb") as f_in, open(dst, "wb") as f_out:
            while True:
                chunk = f_in.read(1024 * 1024)
                if not chunk:
                    break
                f_out.write(chunk)
                copied += len(chunk)
                if total_size > 0:
                    percent = int((copied / total_size) * 100)
                    self.message = f"Downloading the update... {percent}%"
        shutil.copystat(src, dst)

    def _perform_update(self):
        """Background worker function that orchestrates the update process."""
        self.state = "downloading"
        self.message = "Downloading the update..."

        upath, u_info = self._get_update_config()
        if not upath or not u_info:
            return

        update_type = u_info.get("update_type", "installer")
        file_name = u_info.get("file")
        if not file_name:
            self.state = "error"
            self.message = "No file specified in update_info.json."
            logger.error(self.message)
            return

        source_file = os.path.join(upath, file_name)
        if not os.path.exists(source_file):
            self.state = "error"
            self.message = "Update file not found on network share."
            logger.error(self.message)
            return

        temp_dir = tempfile.gettempdir()
        dest_file = os.path.join(temp_dir, file_name)

        try:
            logger.info("Downloading update from %s to %s", source_file, dest_file)
            self._download_with_progress(source_file, dest_file)
            if update_type == "installer":
                self.state = "installing"
                self.message = "Installing the update..."
                os_utils.apply_installer_update(dest_file, temp_dir, upath)
            elif update_type == "zip_major":
                self.state = "installing"
                self.message = "Applying major zip update..."
                os_utils.apply_zip_major_update(dest_file, temp_dir)
            elif update_type in ("folder", "zip"):
                self.dest_file = dest_file
                self.state = "ready_for_live_update"
                self.message = "Applying live update..."
        except OSError as e:
            logger.error("Update failed: %s", e)
            self.state = "error"
            self.message = f"Update failed: {e}"
