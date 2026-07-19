"""
Utility module containing common helper functions.

This module provides functions for path resolution (especially crucial when
handling PyInstaller's temporary `_MEIPASS` directory), data transformation
for frontend chart rendering, and native OS file dialog interactions.
"""

import sys
import os
import subprocess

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


def get_native_directory() -> str:
    """
    Opens a native OS folder selection dialog and returns the selected path.

    This function gracefully handles three distinct environments:
    1. PyWebView Native Window: Uses the built-in PyWebView dialog API.
    2. macOS Browser Fallback: Uses AppleScript to spawn a native Finder dialog.
    3. Windows Browser Fallback: Spawns a hidden Tkinter window to trigger the Win32 dialog.

    Returns:
        str: The absolute path selected by the user, or None if cancelled or failed.
    """
    try:
        # 1. Native Window Integration
        # This completely bypasses the PyInstaller `sys.executable` bugs and uses
        # the OS's native main thread to spawn a beautiful dialog box.
        if PYWEBVIEW_AVAILABLE and len(webview.windows) > 0: # pylint: disable=no-member
            result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER) # pylint: disable=no-member
            if result and isinstance(result, tuple) and len(result) > 0:
                return result[0]
            return None

        # 2. macOS Browser Fallback (if running locally without the native PyWebView window)
        if sys.platform == "darwin":
            script = """
            tell application (path to frontmost application as text)
                set theFolder to choose folder with prompt "Select Directory to Scan:"
                POSIX path of theFolder
            end tell
            """
            result = subprocess.run(
                ["osascript", "-e", script], capture_output=True, text=True, check=False
            )
            return result.stdout.strip() if result.stdout else None

        # 3. Windows Browser Fallback
        py_script = (
            "import tkinter as tk, tkinter.filedialog as fd; "
            "root=tk.Tk(); "
            "root.attributes('-topmost', True); "
            "root.withdraw(); "
            "print(fd.askdirectory()); "
            "root.destroy()"
        )
        creationflags = 0x08000000 if sys.platform == "win32" else 0
        result = subprocess.run(
            [sys.executable, "-c", py_script],
            capture_output=True,
            text=True,
            creationflags=creationflags,
            check=False,
        )
        path = result.stdout.strip() if result.stdout else None

        # Protection check: Make sure we didn't capture the app's startup banner
        if path and os.path.exists(path):
            return path
        return None

    except OSError as e:
        print(f"Error launching dialog: {e}")
        return None
