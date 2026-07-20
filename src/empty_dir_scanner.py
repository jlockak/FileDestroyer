"""
Module for rapidly locating empty directories across the filesystem.

Provides the `EmptyDirScanner` class, which uses multithreading to quickly
scan the filesystem and flag directories that contain no files or subdirectories,
allowing users to clean up residual folder clutter.
"""

import os
import threading
import logging

logger = logging.getLogger(__name__)


class EmptyDirScanner:
    """
    Scans a directory tree in the background to find empty directories.
    A directory is considered empty if it contains no files and all its
    subdirectories are also empty.
    """

    def __init__(self):
        self.is_scanning = False
        self.cancel_requested = False
        self.results = []
        self.scanned_count = 0
        self.lock = threading.Lock()

    def start(self, start_path: str):
        """Starts the empty directory scan in a background thread."""
        with self.lock:
            self.is_scanning = True
            self.cancel_requested = False
            self.results = []
            self.scanned_count = 0

        threading.Thread(
            target=self._scan_worker, args=(start_path,), daemon=True
        ).start()

    def cancel(self):
        """Cancels the ongoing scan."""
        self.cancel_requested = True

    def _scan_worker(self, start_path: str):
        """Worker thread that performs post-order traversal."""
        empty_dirs_found = set()

        try:
            # topdown=False ensures we visit children before their parents
            for root, dirs, files in os.walk(start_path, topdown=False):
                if self.cancel_requested:
                    break
                    
                with self.lock:
                    self.scanned_count += 1

                # If there are any files, it's not empty
                if len(files) > 0:
                    continue

                # Check if all subdirectories are empty
                all_empty = True
                for d in dirs:
                    full_d = os.path.join(root, d)
                    if full_d not in empty_dirs_found:
                        all_empty = False
                        break

                if all_empty:
                    # Don't flag the absolute root start_path as an empty directory to delete
                    if root != start_path:
                        empty_dirs_found.add(root)
                        with self.lock:
                            self.results.append(root)

        except Exception as e:
            logger.error("Error during empty dir scan: %s", e)
        finally:
            with self.lock:
                self.is_scanning = False
