import os
import threading

class TreeNode:
    def __init__(self, path, is_dir, parent=None):
        self.path = path
        self.name = os.path.basename(path) or path  
        self.is_dir = is_dir
        self.parent = parent
        self._size = 0
        self.children = []
        self.access_denied = False
        self.lock = threading.Lock()

    @property
    def size(self):
        return self._size

    def add_size(self, amount):
        with self.lock:
            self._size += amount
        if self.parent:
            self.parent.add_size(amount)