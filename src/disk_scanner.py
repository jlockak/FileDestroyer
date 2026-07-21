"""
Module for high-performance, asynchronous directory traversal and disk space analysis.

This module provides the `DiskScanner` class, which scans a given directory path
recursively using a breadth-first approach in a background thread. It collects metadata
(such as file sizes and access errors) and constructs a hierarchical tree of `TreeNode` objects.
"""

import queue
import os
import threading
import shutil
import logging
from dataclasses import dataclass
from src import tree_node, os_utils

logger = logging.getLogger(__name__)

@dataclass
class _ScanContext:
    """Context for scanning."""
    dirs_to_scan: queue.Queue
    seen_inodes: set
    root_dev: int
    is_windows: bool


class DiskScanner:
    """
    Asynchronously scans a file system directory and builds a hierarchical size tree.

    The scan runs in a background daemon thread so that it does not block the main
    application loop or the REST API, allowing the frontend to poll for live progress.

    Attributes:
        root_node (TreeNode): The root node of the scanned directory tree.
        is_scanning (bool): Indicates if a scan is currently running.
        scanned_count (int): The number of files and directories processed so far.
        nodes_map (dict): A hash map mapping unique object IDs to their TreeNode objects
                          for O(1) lookup during frontend API requests.
        lock (threading.Lock): A thread lock protecting concurrent access to the nodes_map
                               and scan state variables.
        cancel_requested (bool): Flag to signal the background worker thread to abort the scan.
    """

    ext_map = {
        # Video
        ".mp4": "Video", ".mkv": "Video", ".avi": "Video", ".mov": "Video", 
        ".wmv": "Video", ".flv": "Video", ".webm": "Video",
        # Audio
        ".mp3": "Audio", ".wav": "Audio", ".flac": "Audio", ".aac": "Audio", 
        ".ogg": "Audio", ".m4a": "Audio",
        # Image
        ".jpg": "Image", ".jpeg": "Image", ".png": "Image", ".gif": "Image", 
        ".bmp": "Image", ".webp": "Image", ".svg": "Image", ".tiff": "Image",
        # Document
        ".pdf": "Document", ".doc": "Document", ".docx": "Document", ".xls": "Document", 
        ".xlsx": "Document", ".ppt": "Document", ".pptx": "Document", ".txt": "Document", 
        ".csv": "Document", ".rtf": "Document",
        # Archive
        ".zip": "Archive", ".rar": "Archive", ".7z": "Archive", ".tar": "Archive", 
        ".gz": "Archive", ".bz2": "Archive", ".iso": "Archive",
        # Executable
        ".exe": "Executable", ".msi": "Executable", ".apk": "Executable", ".app": "Executable", 
        ".dmg": "Executable", ".pkg": "Executable", ".deb": "Executable", ".rpm": "Executable", 
        ".sh": "Executable", ".bat": "Executable",
        # Code
        ".py": "Code", ".js": "Code", ".ts": "Code", ".html": "Code", ".css": "Code", 
        ".json": "Code", ".xml": "Code", ".c": "Code", ".cpp": "Code", ".h": "Code", 
        ".java": "Code", ".cs": "Code", ".php": "Code", ".rb": "Code", ".go": "Code", 
        ".rs": "Code", ".swift": "Code"
    }

    def __init__(self):
        """Initializes an empty DiskScanner instance."""
        self.root_node = None
        self.is_scanning = False
        self.scanned_count = 0
        self.nodes_map = {}
        self.lock = threading.Lock()
        self.cancel_requested = False
        self.file_categories = {
            "Video": 0,
            "Audio": 0,
            "Image": 0,
            "Document": 0,
            "Archive": 0,
            "Executable": 0,
            "Code": 0,
            "Other": 0,
        }

    def start_scan(self, start_path: str):
        """Begins a new disk scan in a background thread."""
        with self.lock:
            # Reset state for a fresh scan
            self.nodes_map.clear()
            self.scanned_count = 0
            self.root_node = tree_node.TreeNode(start_path, is_dir=True)
            self.nodes_map[str(id(self.root_node))] = self.root_node
            self.is_scanning = True
            self.cancel_requested = False
            for k in self.file_categories:
                self.file_categories[k] = 0

        # Start the BFS traversal in a daemon thread so it dies if the main program exits
        threading.Thread(
            target=self._scan_worker, args=(start_path,), daemon=True
        ).start()

    def cancel_scan(self):
        """Signals the background worker thread to cleanly abort the current scan."""
        self.cancel_requested = True

    def _process_entry(self, entry, current_node, ctx):
        """Processes a single directory entry."""
        # Skip symlinks and Windows junctions to prevent infinite loops
        # or scanning network drives mounted as local folders
        if entry.is_symlink():
            return
        if hasattr(entry, "is_junction") and entry.is_junction():
            return

        # Fetch file metadata without following symlinks
        st = entry.stat(follow_symlinks=False)

        # Unix-only checks: Prevent crossing mount points and traversing hardlink loops
        if not ctx.is_windows:
            if ctx.root_dev is not None and st.st_dev != ctx.root_dev:
                return

            if st.st_ino:
                file_id = (st.st_dev, st.st_ino)
                if file_id in ctx.seen_inodes:
                    return
                ctx.seen_inodes.add(file_id)

        is_dir = entry.is_dir(follow_symlinks=False)
        is_file = entry.is_file(follow_symlinks=False)

        # Skip special files like sockets or block devices
        if not is_dir and not is_file:
            return

        # Create a child node and link it to the tree
        child = tree_node.TreeNode(
            entry.path, is_dir, parent=current_node
        )

        with current_node.lock:
            current_node.children.append(child)
        with self.lock:
            self.nodes_map[str(id(child))] = child

        if is_dir:
            # Enqueue subdirectories for later processing (BFS)
            ctx.dirs_to_scan.put(child)
        else:
            # For files, determine physical disk usage if possible (blocks * 512 bytes),
            # otherwise fall back to logical file size.
            actual_size = (
                st.st_blocks * 512
                if hasattr(st, "st_blocks")
                else st.st_size
            )

            # Recursively propagate the file size up the directory tree
            child.add_size(actual_size)

            # Track categories
            ext = os.path.splitext(entry.name)[1].lower()
            category = self.ext_map.get(ext, "Other")
            with self.lock:
                self.file_categories[category] += actual_size

        self.scanned_count += 1

    def _process_directory(self, current_node, ctx):
        """Processes a single directory during BFS traversal."""
        try:
            with os.scandir(current_node.path) as it:
                for entry in it:
                    if self.cancel_requested:
                        break
                    try:
                        self._process_entry(entry, current_node, ctx)
                    except (PermissionError, OSError):
                        pass
        except (PermissionError, OSError):
            # Mark directories as inaccessible if we can't read their contents
            current_node.access_denied = True

    def _calculate_unaccounted_space(self, start_path):
        """Calculates unaccounted space and adds a hidden node if necessary."""
        try:
            if not self.cancel_requested and os.path.ismount(start_path):
                usage = shutil.disk_usage(start_path)
                unaccounted = usage.used - self.root_node.size
                if unaccounted > 50 * 1024 * 1024:
                    hidden_node = tree_node.TreeNode(
                        ":::SYSTEM_SPACE:::", is_dir=False, parent=self.root_node
                    )
                    hidden_node.name = "Inaccessible / System Space"
                    hidden_node.access_denied = True

                    with self.root_node.lock:
                        self.root_node.children.append(hidden_node)
                    with self.lock:
                        self.nodes_map[str(id(hidden_node))] = hidden_node

                    hidden_node.add_size(unaccounted)
        except PermissionError:
            logger.warning("Permission denied accessing: %s", start_path)
        except OSError as e:
            logger.error("Error calculating inaccessible space for %s: %s", start_path, e)

    def _scan_worker(self, start_path: str):
        """The background worker routine that performs a Breadth-First Search (BFS)."""
        ctx = _ScanContext(queue.Queue(), set(), None, os_utils.is_windows())
        ctx.dirs_to_scan.put(self.root_node)

        try:
            root_st = os.stat(start_path, follow_symlinks=False)
            if not ctx.is_windows:
                ctx.seen_inodes.add((root_st.st_dev, root_st.st_ino))
                ctx.root_dev = root_st.st_dev
        except OSError:
            pass

        try:
            while not ctx.dirs_to_scan.empty():
                if self.cancel_requested:
                    break
                current_node = ctx.dirs_to_scan.get()
                self._process_directory(current_node, ctx)
        finally:
            self._calculate_unaccounted_space(start_path)
            self.is_scanning = False
