"""
Utility module containing common helper functions.

This module provides functions for path resolution (crucial when
handling dynamically loaded static assets in production vs development), 
data transformation for frontend chart rendering, and native OS file dialog interactions.
"""

import sys
import os
import subprocess
import logging
from src import os_utils

logger = logging.getLogger(__name__)

# Safely attempt to load pywebview to detect if we have access to native UI dialogs.
try:
    import webview

    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False


def get_asset_path(relative_path: str) -> str:
    """
    Resolves the absolute path to a bundled resource (HTML, CSS, JS, images).

    When PyInstaller bundles the application into a single executable, it extracts
    the bundled files to a temporary folder located at `sys._MEIPASS` at runtime.
    This function intelligently switches between the local source directory (for development)
    and the `_MEIPASS` directory (for production).

    Args:
        relative_path (str): The relative path to the asset (e.g., 'static/html/base.html').

    Returns:
        str: The absolute path to the asset on the local filesystem.
    """
    try:
        # pylint: disable=protected-access, no-member
        base_path = sys._MEIPASS
    except AttributeError:
        # If running from source, assume the current working directory is the project root
        base_path = os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        )

    return os.path.join(base_path, relative_path)


def get_chart_data(node, current_depth: int = 0, max_depth: int = 2) -> dict:
    """
    Recursively transforms a TreeNode hierarchy into a nested JSON structure
    optimized for rendering the ECharts Sunburst/Treemap visualization.

    To keep the frontend responsive and uncluttered, it aggregates tiny files/folders
    (under a 1.5% size threshold) into an "Other" category and truncates the tree
    beyond a maximum depth.

    Args:
        node (TreeNode): The root node of the tree or subtree.
        current_depth (int): The current recursion depth.
        max_depth (int): The maximum depth to recurse before aggregating children.

    Returns:
        dict: A dictionary formatted for Apache ECharts.
    """
    # Base case: If it's a file or we've hit the depth limit, return a leaf node
    if not node.is_dir or current_depth >= max_depth:
        return {
            "name": node.name,
            "value": node.size,
            "nodeId": str(id(node)),
            "path": node.path,
        }

    children = []
    other_size = 0
    with node.lock:
        sorted_children = sorted(node.children, key=lambda x: x.size, reverse=True)

    threshold = node.size * 0.015
    for child in sorted_children:
        if child.size >= threshold:
            children.append(get_chart_data(child, current_depth + 1, max_depth))
        else:
            other_size += child.size

    if other_size > 0:
        children.append(
            {"name": "Other", "value": other_size, "itemStyle": {"color": "#4B5563"}}
        )

    return {
        "name": node.name,
        "value": node.size,
        "nodeId": str(id(node)),
        "path": node.path,
        "children": children,
    }


def get_native_directory() -> str | None:
    """
    Opens a native OS folder selection dialog and returns the selected path.
    """
    try:
        # 1. Native Window Integration
        if PYWEBVIEW_AVAILABLE and len(webview.windows) > 0: # pylint: disable=no-member
            result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER) # pylint: disable=no-member
            if result and isinstance(result, tuple) and len(result) > 0:
                return result[0]
            return None
    except Exception as e:
        logger.error("PyWebView dialog failed: %s", e)
        
    # 2. Browser Fallback
    return os_utils.get_native_directory_picker()
