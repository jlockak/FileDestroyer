"""
Entry point for the FileDestroyer application.

This module initializes the application by starting a local HTTP server in a background thread
and launching the frontend UI using PyWebView. If PyWebView is not installed, it gracefully
falls back to opening the application in the user's default web browser.

The architecture ensures that the Python backend (HTTP server) runs completely offline
and handles all filesystem operations, while the frontend UI communicates with it
via REST API endpoints.
"""

import os
import sys
import glob
import time
import socket
import webbrowser
import logging
import subprocess
import ctypes
import urllib.request
import urllib.error

from src import helpers, window_api

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------------
# Set AppUserModelID for Windows Taskbar Icon Grouping
# -------------------------------------------------------------------------
try:
    if sys.platform == 'win32':
        MY_APP_ID = 'jlaughlin.filedestroyer.app.1' # Arbitrary unique ID
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(MY_APP_ID)
except (AttributeError, OSError) as e:
    logger.warning("Could not set AppUserModelID: %s", e)

# -------------------------------------------------------------------------
# Orphaned Executable Cleanup
# -------------------------------------------------------------------------
try:
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.getcwd()
    old_exes = glob.glob(os.path.join(exe_dir, "*_old.exe"))
    for old_exe in old_exes:
        try:
            os.remove(old_exe)
        except OSError:
            pass
except (socket.error, OSError) as e:
    logger.error("Cleanup error: %s", e)

# -------------------------------------------------------------------------
# PyWebView Initialization
# -------------------------------------------------------------------------
try:
    import webview
    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False
    logger.warning("'pywebview' library is not installed.")


def find_free_port() -> int:
    """Finds and returns an available, unprivileged network port on the local machine."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]


def main():
    """Main application loop."""
    logger.info("--- File Destroyer (Airgapped / Offline Edition) ---")

    while True:
        port = find_free_port()

        # Spawn the backend server as a separate process
        backend_args = [sys.executable, "-m", "src.backend_server", str(port)]
        if not PYWEBVIEW_AVAILABLE:
            backend_args.append("--fallback")

        with subprocess.Popen(backend_args) as backend_proc:
            app_url = f"http://127.0.0.1:{port}"
            logger.info("Backend Server spawned securely on %s", app_url)

            # Wait for the backend to come online
            for _ in range(50):
                try:
                    with urllib.request.urlopen(app_url, timeout=0.5):
                        break
                except urllib.error.URLError:
                    time.sleep(0.1)

            if PYWEBVIEW_AVAILABLE:
                logger.info("Launching native window via PyWebView...")
                icon_path = helpers.get_asset_path(os.path.join('static', 'images', 'icon.ico'))
                win_api = window_api.WindowAPI()
                win_api.set_backend_info(backend_proc, port)

                webview.create_window(
                    'File Destroyer',
                    app_url,
                    width=1280,
                    height=800,
                    background_color='#030712',
                    frameless=True,
                    easy_drag=False,
                    js_api=win_api
                )

                if os.path.exists(icon_path):
                    webview.start(icon=icon_path)
                else:
                    webview.start()
                
                logger.info("Shutting down backend gracefully...")
                backend_proc.terminate()
                backend_proc.wait()
                break # Exit the app completely
            else:
                logger.info("'pywebview' not found. Falling back to native chromeless browser.")
                logger.info("Tip: Run 'pip install pywebview' for a fully embedded app experience.")
                
                # Attempt to launch Edge or Chrome in chromeless "app" mode for a native feel
                app_launched = False
                if sys.platform == 'win32':
                    for browser_cmd in ['msedge', 'chrome']:
                        try:
                            # Use cmd.exe /c start to rely on Windows Registry for browser paths
                            result = subprocess.run(
                                f'cmd.exe /c "start {browser_cmd} --app={app_url}"', 
                                shell=True, capture_output=True
                            )
                            if result.returncode == 0:
                                app_launched = True
                                logger.info(f"Launched {browser_cmd} in app mode.")
                                break
                        except Exception as e:
                            logger.debug(f"Failed to launch {browser_cmd}: {e}")
                
                if not app_launched:
                    webbrowser.open(app_url)
                    logger.info("Launched default web browser.")
                    
                logger.info("Web Engine running. Close terminal or press Ctrl+C to exit.")

                try:
                    while backend_proc.poll() is None:
                        time.sleep(1)
                except KeyboardInterrupt:
                    pass

                exit_code = backend_proc.poll()
                if exit_code == 42:
                    logger.info("Backend requested a restart (Live Update). Respawning...")
                    continue
                else:
                    logger.info("Shutting down backend gracefully...")
                    try:
                        backend_proc.terminate()
                        backend_proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        backend_proc.kill()
                    break # Exit the app completely


if __name__ == "__main__":
    main()
