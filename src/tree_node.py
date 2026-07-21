"""
Module defining the core data structure for the file system tree.

The `TreeNode` class represents a single file or directory in the scanned hierarchy.
It supports thread-safe size propagation, allowing background scanner threads to
increment file sizes and have those sizes automatically roll up to parent directories.
"""

import os
import threading


class TreeNode:
    """
    Represents a node (file or directory) in the file system tree.

    Attributes:
        path (str): The absolute path of the file or directory on the file system.
        is_dir (bool): True if this node represents a directory, False if it's a file.
        parent (TreeNode, optional): Reference to the parent directory's node.
        children (list): A list of child `TreeNode` instances (if this is a directory).
        access_denied (bool): Flag indicating if the scanner lacked permissions to read this path.
        lock (threading.Lock): A thread lock protecting the `_size` and `children` attributes
                               from race conditions during concurrent scanning.
    """

    def __init__(self, path: str, is_dir: bool, parent=None):
        """
        Initializes a new TreeNode.

        Args:
            path (str): The absolute path of the node.
            is_dir (bool): Indicates if the node is a directory.
            parent (TreeNode, optional): The parent node in the tree hierarchy. Defaults to None.
        """
        self.path = path
        self.is_dir = is_dir
        self.parent = parent
        self._size = 0
        self.children = []
        self.access_denied = False
        self.lock = threading.Lock()

    @property
    def name(self) -> str:
        """
        Returns the base name of the file or directory.
        If path is a root drive (e.g., 'C:\\'), basename is empty, so fallback to path.
        """
        return os.path.basename(self.path) or self.path

    @property
    def size(self) -> int:
        """
        Returns the total accumulated size of this node (and all its children) in bytes.

        Returns:
            int: The size in bytes.
        """
        return self._size

    def add_size(self, amount: int):
        """
        Thread-safely increments the size of this node and recursively propagates
        the size increase up the tree to the root node.

        This method is called by the `DiskScanner` whenever it finishes stat-ing a file.
        The use of a threading Lock ensures that concurrent file scans don't result in
        lost updates to the directory size totals.

        Args:
            amount (int): The number of bytes to add to this node's total size.
        """
        with self.lock:
            self._size += amount

        # Recursively roll up the size to the parent directory
        if self.parent:
            self.parent.add_size(amount)
