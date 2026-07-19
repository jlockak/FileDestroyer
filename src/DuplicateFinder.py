"""
Module for efficiently identifying duplicate files across a scanned directory tree.

This module implements a highly optimized, two-pass hashing algorithm designed 
to minimize expensive disk I/O operations by filtering candidates aggressively 
based on file size and partial (fast) hashing before falling back to full cryptographic hashing.
"""

import threading
import hashlib
import concurrent.futures
import os

class DuplicateFinder:
    """
    Asynchronous engine to find exact duplicate files via a high-performance two-pass hashing algorithm.
    
    The engine runs in a background thread to prevent blocking the UI, allowing the frontend
    to poll for live progress updates. It relies on the `DiskScanner` to have already populated
    the file system tree.

    Attributes:
        scanner (DiskScanner): Reference to the scanner that holds the populated file tree.
        is_running (bool): Indicates if the duplicate finding process is currently active.
        progress (float): A counter indicating how many files have been processed.
        total (int): The total number of candidate files to be processed.
        results (list): A list of dictionaries containing the final duplicate file groups.
    """
    def __init__(self, scanner):
        """
        Initializes the DuplicateFinder.

        Args:
            scanner (DiskScanner): The scanner instance containing the complete `nodes_map`.
        """
        self.scanner = scanner
        self.is_running = False
        self.progress = 0
        self.total = 0
        self.results = []
    
    def start(self):
        """
        Begins the asynchronous duplicate finding process in a background thread.
        """
        if self.is_running: return
        self.is_running = True
        self.results = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        """
        The background worker routine that orchestrates the duplicate finding algorithm.
        
        Algorithm Overview:
        1. Group all files by exact byte size. Files with unique sizes are discarded.
        2. Fast Pass: Hash only the first 4KB of remaining candidates. Discard files with unique fast hashes.
        3. Full Pass: Perform a full SHA-256 hash on the survivors to confirm exact byte-for-byte duplication.
        """
        try:
            # 1. Gather all files mapped by exact byte size
            files_by_size = {}
            with self.scanner.lock:
                for node in self.scanner.nodes_map.values():
                    # Only consider regular files that we have read access to and are not empty (0 bytes)
                    if not node.is_dir and not node.access_denied and node.size > 0:
                        files_by_size.setdefault(node.size, []).append(node)
            
            # Filter out unique sizes immediately (Fastest elimination method - O(n) operation)
            candidates = [nodes for nodes in files_by_size.values() if len(nodes) > 1]
            self.total = sum(len(nodes) for nodes in candidates)
            self.progress = 0
            
            def process_hashes(node_list, fast_mode):
                """
                Helper function to execute file hashing concurrently.
                
                Args:
                    node_list (list): A list of lists, where each inner list contains TreeNode candidates.
                    fast_mode (bool): If True, only hashes the first 4KB of the file.

                Returns:
                    dict: A mapping of file hashes to a list of matching TreeNodes.
                """
                hash_groups = {}
                
                # ThreadPoolExecutor is excellent here since file hashing is highly I/O bound.
                # It allows multiple threads to wait on disk reads concurrently.
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future_to_node = {}
                    for nodes in node_list:
                        for node in nodes:
                            if not self.is_running: return hash_groups
                            
                            # Double-check existence in case files were deleted during the scan
                            if not os.path.exists(node.path): continue
                            
                            # Submit the hashing task to the thread pool
                            future = executor.submit(self._get_hash, node.path, fast=fast_mode)
                            future_to_node[future] = node
                    
                    # Process results as soon as they complete, regardless of submission order
                    for future in concurrent.futures.as_completed(future_to_node):
                        if not self.is_running: return hash_groups
                        node = future_to_node[future]
                        try:
                            fh = future.result()
                            if fh:
                                hash_groups.setdefault(fh, []).append(node)
                        except Exception:
                            # Silently ignore files that became unreadable (e.g., locked by another process)
                            pass
                        
                        # Increment progress. Fast hashing is much quicker, so we weight it less
                        # heavily than a full deep hash in the UI progress bar.
                        self.progress += 0.2 if fast_mode else 1
                return hash_groups

            # 2. First Pass: Hash only the first 4KB in parallel
            # This aggressively eliminates files that have the same size but completely different headers
            # (e.g., two different 10MB video files).
            fast_hash_groups = process_hashes(candidates, fast_mode=True)
            if not self.is_running: return
            
            # Retain only groups that still have multiple matching files after the fast hash
            deep_candidates = [nodes for nodes in fast_hash_groups.values() if len(nodes) > 1]
            
            # Recalculate remaining workload for the deep hashing phase
            self.progress = 0
            self.total = sum(len(nodes) for nodes in deep_candidates)
            
            # 3. Second Pass: Full cryptographic hash in parallel for survivors
            # This guarantees that the remaining files are 100% byte-for-byte identical.
            full_hash_groups = process_hashes(deep_candidates, fast_mode=False)
            if not self.is_running: return
            
            # 4. Finalize Results
            # Format the data into a JSON-friendly structure for the frontend UI
            for file_hash, nodes in full_hash_groups.items():
                if len(nodes) > 1:
                    self.results.append({
                        'hash': file_hash,
                        'size': nodes[0].size,
                        'files': [{'id': str(id(n)), 'path': n.path, 'name': n.name, 'size': n.size} for n in nodes]
                    })
            
            # Sort the duplicate groups by file size (largest duplicates first)
            self.results.sort(key=lambda x: x['size'], reverse=True)
            
        except Exception as e:
            print(f"[BACKEND: DUPES] Error: {e}")
        finally:
            self.is_running = False

    def _get_hash(self, path: str, fast: bool = False) -> str:
        """
        Computes the SHA-256 hash of a file.

        Args:
            path (str): The absolute path to the file.
            fast (bool): If True, only hashes the first 4KB of the file. If False, hashes the entire file.

        Returns:
            str: The hex digest of the computed hash, or None if the file could not be read.
        """
        hasher = hashlib.sha256()
        try:
            with open(path, 'rb') as f:
                if fast:
                    # Only read the first 4096 bytes
                    hasher.update(f.read(4096))
                else:
                    # Read the file in 64KB chunks to prevent unbounded memory usage on massive files
                    while chunk := f.read(65536):
                        hasher.update(chunk)
            return hasher.hexdigest()
        except Exception:
            return None