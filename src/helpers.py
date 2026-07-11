import sys
import os
import subprocess

try:
    import webview
    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False

def get_asset_path(relative_path):
    """
    Get absolute path to resource, works for dev and for PyInstaller.
    When PyInstaller bundles the app, it extracts files to a temp folder _MEIPASS.
    """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),".."))

    return os.path.join(base_path, relative_path)

def get_chart_data(node, current_depth=0, max_depth=2):
    if not node.is_dir or current_depth >= max_depth:
        return {"name": node.name, "value": node.size, "nodeId": str(id(node)), "path": node.path}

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
        children.append({"name": "Other", "value": other_size, "itemStyle": {"color": "#4B5563"}})

    return {
        "name": node.name,
        "value": node.size,
        "nodeId": str(id(node)),
        "path": node.path,
        "children": children
    }

def get_native_directory():
    try:
        # 1. PROPER FIX: Use PyWebView's built-in native UI dialog!
        # This completely bypasses the PyInstaller/sys.executable bug and uses
        # the OS's native main thread to spawn a beautiful dialog box.
        if PYWEBVIEW_AVAILABLE and len(webview.windows) > 0:
            result = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
            if result and isinstance(result, tuple) and len(result) > 0:
                return result[0]
            return None

        # 2. Mac Browser Fallback (if running locally without the native window)
        if sys.platform == 'darwin':
            script = '''
            tell application (path to frontmost application as text)
                set theFolder to choose folder with prompt "Select Directory to Scan:"
                POSIX path of theFolder
            end tell
            '''
            result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
            return result.stdout.strip() if result.stdout else None

        # 3. Windows Browser Fallback
        else:
            py_script = (
                "import tkinter as tk, tkinter.filedialog as fd; "
                "root=tk.Tk(); "
                "root.attributes('-topmost', True); "
                "root.withdraw(); "
                "print(fd.askdirectory()); "
                "root.destroy()"
            )
            creationflags = 0x08000000 if sys.platform == 'win32' else 0
            result = subprocess.run(
                [sys.executable, "-c", py_script],
                capture_output=True,
                text=True,
                creationflags=creationflags
            )
            path = result.stdout.strip() if result.stdout else None

            # Protection check: Make sure we didn't capture the app's startup banner
            if path and os.path.exists(path):
                return path
            return None

    except Exception as e:
        print(f"Error launching dialog: {e}")
        return None