"""
Module providing a Python-to-JavaScript bridge for native window management.

When the application is run in a PyWebView native window, the `WindowAPI` class
is injected directly into the JavaScript context. This allows the frontend React/JS
code to call these Python methods as asynchronous functions to control the native
OS window (minimize, maximize, close) since we are using a custom frameless titlebar.
"""
# pylint: disable=import-error

import webview


class WindowAPI:
    """
    Exposes native window controls to the frontend JavaScript environment.

    In the frontend, these methods can be called via `window.pywebview.api.method_name()`.

    Attributes:
        _is_maximized (bool): Internal state tracking whether the window is currently maximized.
    """

    def __init__(self):
        """Initializes the window API state."""
        self._is_maximized = False
        self.backend_proc = None
        self.port = None

    def set_backend_info(self, proc, port):
        self.backend_proc = proc
        self.port = port

    def minimize(self):
        """
        Minimizes the native OS window to the taskbar.
        """
        if webview.windows:
            webview.windows[0].minimize()

    def toggle_maximize(self):
        """
        Toggles the native OS window between maximized (fullscreen) and restored (windowed) states.
        """
        if webview.windows:
            if self._is_maximized:
                webview.windows[0].restore()
                self._is_maximized = False
            else:
                webview.windows[0].maximize()
                self._is_maximized = True

    def close(self):
        """
        Destroys the native OS window, which subsequently triggers the shutdown
        of the background HTTP server and gracefully exits the application.
        """
        if webview.windows:
            webview.windows[0].destroy()

    def apply_live_update(self, dest_file: str):
        """
        Orchestrates a zero-downtime live update of the Python backend.
        Extracts the zip, overwrites the source files, and restarts the backend subprocess
        without ever closing the native window.
        """
        import os
        import sys
        import time
"""
Module providing a Python-to-JavaScript bridge for native window management.

When the application is run in a PyWebView native window, the `WindowAPI` class
is injected directly into the JavaScript context. This allows the frontend React/JS
code to call these Python methods as asynchronous functions to control the native
OS window (minimize, maximize, close) since we are using a custom frameless titlebar.
"""
# pylint: disable=import-error

import webview


class WindowAPI:
    """
    Exposes native window controls to the frontend JavaScript environment.

    In the frontend, these methods can be called via `window.pywebview.api.method_name()`.

    Attributes:
        _is_maximized (bool): Internal state tracking whether the window is currently maximized.
    """

    def __init__(self):
        """Initializes the window API state."""
        self._is_maximized = False
        self.backend_proc = None
        self.port = None

    def set_backend_info(self, proc, port):
        self.backend_proc = proc
        self.port = port

    def minimize(self):
        """
        Minimizes the native OS window to the taskbar.
        """
        if webview.windows:
            webview.windows[0].minimize()

    def toggle_maximize(self):
        """
        Toggles the native OS window between maximized (fullscreen) and restored (windowed) states.
        """
        if webview.windows:
            if self._is_maximized:
                webview.windows[0].restore()
                self._is_maximized = False
            else:
                webview.windows[0].maximize()
                self._is_maximized = True

    def close(self):
        """
        Destroys the native OS window, which subsequently triggers the shutdown
        of the background HTTP server and gracefully exits the application.
        """
        if webview.windows:
            webview.windows[0].destroy()

    def apply_live_update(self, dest_file: str):
        """
        Orchestrates a zero-downtime live update of the Python backend.
        Extracts the zip, overwrites the source files, and restarts the backend subprocess
        without ever closing the native window.
        """
        try:
            import os
            import sys
            import time
            import shutil
            import tempfile
            import zipfile
            import subprocess
            import urllib.request
            import urllib.error
            import traceback
            
            # Check write permissions
            current_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            if not os.access(current_dir, os.W_OK):
                return {"success": False, "error": f"Insufficient permissions to update directory: {current_dir}. Please run as Administrator."}
            
            temp_dir = tempfile.gettempdir()
            extract_dir = os.path.join(temp_dir, "filedestroyer_update_" + str(int(time.time())))
            os.makedirs(extract_dir, exist_ok=True)
            
            with zipfile.ZipFile(dest_file, "r") as zip_ref:
                zip_ref.extractall(extract_dir)
                
            # 1. Kill backend
            if self.backend_proc:
                self.backend_proc.terminate()
                self.backend_proc.wait()
                
            # 2. Overwrite src/ and static/
            shutil.copytree(os.path.join(extract_dir, "src"), os.path.join(current_dir, "src"), dirs_exist_ok=True)
            shutil.copytree(os.path.join(extract_dir, "static"), os.path.join(current_dir, "static"), dirs_exist_ok=True)
            
            # 3. Respawn backend
            self.backend_proc = subprocess.Popen([sys.executable, "-m", "src.backend_server", str(self.port)])
            
            # 4. Wait for it to come online
            url = f"http://127.0.0.1:{self.port}/"
            for _ in range(30):
                try:
                    urllib.request.urlopen(url, timeout=0.5)
                    break
                except urllib.error.URLError:
                    time.sleep(0.2)
                    
            # 5. Return and let frontend reload the UI
            return {"success": True}
        except Exception as e:
            import traceback
            return {"success": False, "error": str(e), "traceback": traceback.format_exc()}
