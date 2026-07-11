import queue
import os
import threading
import sys
import shutil
from src import TreeNode

class DiskScanner:
    def __init__(self):
        self.root_node = None
        self.is_scanning = False
        self.scanned_count = 0
        self.nodes_map = {}
        self.lock = threading.Lock()
        self.cancel_requested = False  # FIXED: Re-added the flag!

    def start_scan(self, start_path):
        with self.lock:
            self.nodes_map.clear()
            self.scanned_count = 0
            self.root_node = TreeNode.TreeNode(start_path, is_dir=True)
            self.nodes_map[str(id(self.root_node))] = self.root_node
            self.is_scanning = True
            self.cancel_requested = False  # FIXED: Reset flag on start

        threading.Thread(target=self._scan_worker, args=(start_path,), daemon=True).start()

    def cancel_scan(self):
        # FIXED: Re-added the method the API calls to stop the scan
        self.cancel_requested = True

    def _scan_worker(self, start_path):
        dirs_to_scan = queue.Queue()
        dirs_to_scan.put(self.root_node)

        seen_inodes = set()
        root_dev = None
        is_windows = sys.platform == 'win32'

        try:
            root_st = os.stat(start_path, follow_symlinks=False)
            if not is_windows:
                seen_inodes.add((root_st.st_dev, root_st.st_ino))
                root_dev = root_st.st_dev
        except OSError:
            pass

        try:
            while not dirs_to_scan.empty():
                if self.cancel_requested:
                    break

                current_node = dirs_to_scan.get()
                try:
                    with os.scandir(current_node.path) as it:
                        for entry in it:
                            if self.cancel_requested:
                                break

                            try:
                                # Skip symlinks and Windows junctions to prevent infinite loops
                                if entry.is_symlink(): continue
                                if hasattr(entry, 'is_junction') and entry.is_junction(): continue

                                st = entry.stat(follow_symlinks=False)

                                # Unix-only checks: Prevent crossing mount points and traversing hardlink loops
                                if not is_windows:
                                    if root_dev is not None and st.st_dev != root_dev:
                                        continue

                                    if st.st_ino != 0:
                                        file_id = (st.st_dev, st.st_ino)
                                        if file_id in seen_inodes:
                                            continue
                                        seen_inodes.add(file_id)

                                is_dir = entry.is_dir(follow_symlinks=False)
                                is_file = entry.is_file(follow_symlinks=False)
                                if not is_dir and not is_file: continue

                                child = TreeNode.TreeNode(entry.path, is_dir, parent=current_node)

                                with current_node.lock:
                                    current_node.children.append(child)
                                with self.lock:
                                    self.nodes_map[str(id(child))] = child

                                if is_dir:
                                    dirs_to_scan.put(child)
                                else:
                                    actual_size = st.st_blocks * 512 if hasattr(st, 'st_blocks') else st.st_size
                                    child.add_size(actual_size)

                            except (PermissionError, OSError):
                                pass

                            self.scanned_count += 1
                except (PermissionError, OSError):
                    current_node.access_denied = True
        finally:
            try:
                # Only run the inaccessible space math if the scan finished naturally
                if not self.cancel_requested and os.path.ismount(start_path):
                    usage = shutil.disk_usage(start_path)
                    unaccounted = usage.used - self.root_node.size

                    if unaccounted > 50 * 1024 * 1024:
                        hidden_node = TreeNode.TreeNode(":::SYSTEM_SPACE:::", is_dir=False, parent=self.root_node)
                        hidden_node.name = "Inaccessible / System Space"
                        hidden_node.access_denied = True

                        with self.root_node.lock:
                            self.root_node.children.append(hidden_node)
                        with self.lock:
                            self.nodes_map[str(id(hidden_node))] = hidden_node

                        hidden_node.add_size(unaccounted)
            except Exception as e:
                print(f"Error calculating inaccessible space: {e}")

            self.is_scanning = False