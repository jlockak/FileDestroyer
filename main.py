import os
import sys
import glob
import threading
import time
import socket
import webbrowser
from http.server import HTTPServer
from src import WebAppAPIHandler, helpers, WindowAPI

# Cleanup any _old.exe files leftover from a bare executable update
try:
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.getcwd()
    old_exes = glob.glob(os.path.join(exe_dir, "*_old.exe"))
    for old_exe in old_exes:
        try:
            os.remove(old_exe)
        except OSError:
            pass
except Exception as e:
    print(f"[BACKEND] Cleanup error: {e}")

# Safely attempt to load native webview wrapper
try:
    import webview
    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False

def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]

def main():
    print("\n--- File Destroyer (Airgapped / Offline Edition) ---")

    port = find_free_port()
    server = HTTPServer(('localhost', port), WebAppAPIHandler.WebAppAPIHandler)

    # Run the server in a background thread so the main thread can host the UI
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print(f"Backend Server running securely on http://localhost:{port}")

    app_url = f"http://localhost:{port}"

    if PYWEBVIEW_AVAILABLE:
        print("[BACKEND] Launching native window via PyWebView...")

        # Look for the .png version of the icon for the window title bar/taskbar
        icon_path = helpers.get_asset_path(os.path.join('static', 'images', 'icon.ico'))

        window_api = WindowAPI.WindowAPI()

        # Creates a standalone native window using the OS's built-in web engine
        webview.create_window(
            'File Destroyer',
            app_url,
            width=1280,
            height=800,
            background_color='#030712',
            frameless=True,
            easy_drag=False,
            js_api=window_api
        )

        # Send icon into the start() parameter if it exists
        if os.path.exists(icon_path):
            webview.start(icon=icon_path)
        else:
            webview.start()
    else:
        print("[BACKEND] 'pywebview' not found. Falling back to default web browser.")
        print("Tip: Run 'pip install pywebview' for a native app experience.")
        webbrowser.open(app_url)
        print("[BACKEND] Web Engine running. Close terminal or press Ctrl+C to exit.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    print("\n[BACKEND] Shutting down server gracefully...")
    server.shutdown()
    server.server_close()

if __name__ == "__main__":
    main()