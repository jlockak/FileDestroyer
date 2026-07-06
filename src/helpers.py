import sys
import os
import subprocess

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
        if sys.platform == 'darwin':
            script = '''
            tell application (path to frontmost application as text)
                set theFolder to choose folder with prompt "Select Directory to Scan:"
                POSIX path of theFolder
            end tell
            '''
            result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
            return result.stdout.strip() if result.stdout else None
            
        elif sys.platform == 'win32':
            ps_script = '''
            $app = New-Object -com Shell.Application
            $folder = $app.BrowseForFolder(0, "Select Directory to Scan", 0, 0)
            if ($folder) { Write-Output $folder.Self.Path }
            '''
            result = subprocess.run(["powershell", "-Command", ps_script], capture_output=True, text=True, creationflags=0x08000000)
            return result.stdout.strip() if result.stdout else None
            
        else:
            py_script = "import tkinter as tk, tkinter.filedialog as fd; root=tk.Tk(); root.attributes('-topmost', True); root.withdraw(); print(fd.askdirectory()); root.destroy()"
            result = subprocess.run([sys.executable, "-c", py_script], capture_output=True, text=True)
            return result.stdout.strip() if result.stdout else None
    except Exception:
        return None