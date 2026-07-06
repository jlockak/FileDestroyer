import threading
import hashlib
import concurrent.futures
import os

class DuplicateFinder:
    """Async engine to find exact duplicate files via a high-performance two-pass hashing algorithm."""
    def __init__(self, scanner):
        self.scanner = scanner
        self.is_running = False
        self.progress = 0
        self.total = 0
        self.results = []
    
    def start(self):
        if self.is_running: return
        self.is_running = True
        self.results = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            # 1. Gather all files mapped by exact byte size
            files_by_size = {}
            with self.scanner.lock:
                for node in self.scanner.nodes_map.values():
                    if not node.is_dir and not node.access_denied and node.size > 0:
                        files_by_size.setdefault(node.size, []).append(node)
            
            # Filter out unique sizes immediately (Fastest elimination)
            candidates = [nodes for nodes in files_by_size.values() if len(nodes) > 1]
            self.total = sum(len(nodes) for nodes in candidates)
            self.progress = 0
            
            # Helper to process hashing in parallel threads
            def process_hashes(node_list, fast_mode):
                hash_groups = {}
                # ThreadPoolExecutor is excellent here since file hashing is highly I/O bound
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future_to_node = {}
                    for nodes in node_list:
                        for node in nodes:
                            if not self.is_running: return hash_groups
                            if not os.path.exists(node.path): continue
                            future = executor.submit(self._get_hash, node.path, fast=fast_mode)
                            future_to_node[future] = node
                    
                    for future in concurrent.futures.as_completed(future_to_node):
                        if not self.is_running: return hash_groups
                        node = future_to_node[future]
                        try:
                            fh = future.result()
                            if fh:
                                hash_groups.setdefault(fh, []).append(node)
                        except Exception:
                            pass
                        
                        self.progress += 0.2 if fast_mode else 1
                return hash_groups

            # 2. First Pass: Hash only the first 4KB in parallel
            fast_hash_groups = process_hashes(candidates, fast_mode=True)
            if not self.is_running: return
            
            deep_candidates = [nodes for nodes in fast_hash_groups.values() if len(nodes) > 1]
            
            # Recalculate remaining workload for deep hashing
            self.progress = 0
            self.total = sum(len(nodes) for nodes in deep_candidates)
            
            # 3. Second Pass: Full cryptographic hash in parallel for survivors
            full_hash_groups = process_hashes(deep_candidates, fast_mode=False)
            if not self.is_running: return
            
            # 4. Finalize Results
            for file_hash, nodes in full_hash_groups.items():
                if len(nodes) > 1:
                    self.results.append({
                        'hash': file_hash,
                        'size': nodes[0].size,
                        'files': [{'id': str(id(n)), 'path': n.path, 'name': n.name, 'size': n.size} for n in nodes]
                    })
            
            self.results.sort(key=lambda x: x['size'], reverse=True)
        except Exception as e:
            print(f"[BACKEND: DUPES] Error: {e}")
        finally:
            self.is_running = False

    def _get_hash(self, path, fast=False):
        hasher = hashlib.sha256()
        try:
            with open(path, 'rb') as f:
                if fast:
                    hasher.update(f.read(4096))
                else:
                    while chunk := f.read(65536):
                        hasher.update(chunk)
            return hasher.hexdigest()
        except Exception:
            return None