"""
Module defining the REST API and static file server for the frontend UI.

This module provides the `WebAppAPIHandler` class, a custom HTTP request handler
that bridges the JavaScript frontend with the Python backend. It handles:
- Serving static HTML, CSS, JS, and image assets.
- Routing REST API requests (e.g., fetching drives, scanning directories, finding duplicates).
- Interfacing with the file system securely to delete files.
- Managing the complex, multi-stage application auto-update process.
"""

import os
import json
import shutil
import sys
import subprocess
import string
import time
import threading
import tempfile
import zipfile
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler

# pylint: disable=import-error
from jinja2 import Environment, FileSystemLoader, select_autoescape

from src import disk_scanner, duplicate_finder
from src import helpers
from src import version

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

APPDATA = os.environ.get("APPDATA", os.path.expanduser("~"))
CONFIG_DIR = os.path.join(APPDATA, "FileDestroyer")
os.makedirs(CONFIG_DIR, exist_ok=True)
CONFIG_FILE = os.path.join(CONFIG_DIR, "disk_analyzer_config.json")
SCANNER = disk_scanner.DiskScanner()
DUPE_FINDER = duplicate_finder.DuplicateFinder(SCANNER)


# We use a global state dictionary for updates, but we wrap it in a class to avoid 'global' keyword
class UpdateState:  # pylint: disable=too-few-public-methods
    """Holds state for the auto-updater."""

    state = "idle"
    message = ""


class WebAppAPIHandler(BaseHTTPRequestHandler):  # pylint: disable=too-many-public-methods
    """
    Custom HTTP request handler for the FileDestroyer backend.

    This class extends Python's built-in `BaseHTTPRequestHandler` to provide routing
    logic for both static file serving and RESTful API endpoints. Since the HTTP
    server runs in a dedicated background thread, all methods here are executed
    concurrently alongside the main PyWebView UI thread.
    """

    def do_GET(self):  # pylint: disable=invalid-name
        """Handles all incoming HTTP GET requests."""
        parsed_url = urlparse(self.path)

        match parsed_url.path:
            case "/":
                self.handle_index()
            case path if path.startswith("/static/js/"):
                self.handle_static_js(path)
            case "/api/drives":
                self.handle_api_drives()
            case path if path.startswith("/static/images/"):
                self.handle_static_images(path)
            case "/api/status":
                self.handle_api_status()
            case "/api/node":
                self.handle_api_node(parsed_url.query)
            case "/api/dupes/status":
                self.handle_api_dupes_status()
            case "/api/settings":
                self.handle_api_settings()
            case "/api/update/check":
                self.handle_api_update_check()
            case "/api/update/status":
                self.handle_api_update_status()
            case _:
                self.send_response(404)
                self.end_headers()

    def handle_index(self):
        """Serves the main application HTML (layout.html)."""
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()

        template_dir = helpers.get_asset_path(os.path.join("static", "templates"))
        env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html", "xml"])
        )
        template = env.get_template("layout.html")

        html_content = template.render()
        self.wfile.write(html_content.encode("utf-8"))

    def handle_static_js(self, path):
        """Serves JavaScript files."""
        filename = os.path.basename(path)
        if filename.endswith(".js"):
            filepath = helpers.get_asset_path(os.path.join("static", "js", filename))
            if os.path.exists(filepath):
                self.send_response(200)
                self.send_header("Content-type", "application/javascript")
                self.end_headers()
                with open(filepath, "rb") as file_obj:
                    self.wfile.write(file_obj.read())
            else:
                self.send_response(404)
                self.end_headers()

    def _get_win_drives(self):
        """Gets Windows drives."""
        drives = []
        for letter in string.ascii_uppercase:
            path = f"{letter}:\\"
            if os.path.exists(path):
                try:
                    usage = shutil.disk_usage(path)
                    if usage.total > 0:
                        drives.append(
                            {
                                "name": f"Local Disk ({letter}:)",
                                "path": path,
                                "total": usage.total,
                                "used": usage.used,
                                "free": usage.free,
                                "is_favorite": False,
                            }
                        )
                except OSError:
                    pass
        return drives

    def _get_mac_drives(self):
        """Gets macOS drives."""
        drives = []
        try:
            usage = shutil.disk_usage("/")
            drives.append(
                {
                    "name": "Macintosh HD",
                    "path": "/",
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                    "is_favorite": False,
                }
            )
            if os.path.exists("/Volumes"):
                for vol in os.listdir("/Volumes"):
                    path = os.path.join("/Volumes", vol)
                    if os.path.ismount(path):
                        try:
                            usage = shutil.disk_usage(path)
                            drives.append(
                                {
                                    "name": vol,
                                    "path": path,
                                    "total": usage.total,
                                    "used": usage.used,
                                    "free": usage.free,
                                    "is_favorite": False,
                                }
                            )
                        except OSError:
                            pass
        except OSError:
            pass
        return drives

    def _get_linux_drives(self):
        """Gets Linux drives."""
        drives = []
        try:
            usage = shutil.disk_usage("/")
            drives.append(
                {
                    "name": "Root File System",
                    "path": "/",
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                    "is_favorite": False,
                }
            )
        except OSError:
            pass
        return drives

    def _get_favorite_drives(self):
        """Gets network favorite drives."""
        drives = []
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                    config = json.load(config_file)
                    for fav in config.get("favorites", []):
                        path = fav["path"]
                        if os.path.exists(path):
                            usage = shutil.disk_usage(path)
                            drives.append(
                                {
                                    "name": fav["name"],
                                    "path": path,
                                    "total": usage.total,
                                    "used": usage.used,
                                    "free": usage.free,
                                    "is_favorite": True,
                                    "offline": False,
                                }
                            )
                        else:
                            drives.append(
                                {
                                    "name": fav["name"],
                                    "path": path,
                                    "total": 0,
                                    "used": 0,
                                    "free": 0,
                                    "is_favorite": True,
                                    "offline": True,
                                }
                            )
            except (OSError, json.JSONDecodeError):
                pass
        return drives

    def handle_api_drives(self):
        """Enumerates available OS drives and saved network favorites."""
        if sys.platform == "win32":
            drives = self._get_win_drives()
        elif sys.platform == "darwin":
            drives = self._get_mac_drives()
        else:
            drives = self._get_linux_drives()

        if not any(d for d in drives if not d.get("is_favorite")):
            try:
                fallback = os.path.abspath(os.sep)
                usage = shutil.disk_usage(fallback)
                drives.append(
                    {
                        "name": "Main Drive",
                        "path": fallback,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                        "is_favorite": False,
                    }
                )
            except OSError:
                pass

        drives.extend(self._get_favorite_drives())

        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(drives).encode("utf-8"))

    def handle_static_images(self, path):
        """Serves image assets."""
        filename = os.path.basename(path)
        filepath = helpers.get_asset_path(os.path.join("static", "images", filename))

        if os.path.exists(filepath):
            self.send_response(200)
            if filename.endswith(".svg"):
                self.send_header("Content-type", "image/svg+xml")
            elif filename.endswith(".png"):
                self.send_header("Content-type", "image/png")
            elif filename.endswith(".icns") or filename.endswith(".ico"):
                self.send_header("Content-type", "image/x-icon")
            else:
                self.send_header("Content-type", "application/octet-stream")
            self.end_headers()
            with open(filepath, "rb") as file_obj:
                self.wfile.write(file_obj.read())
        else:
            self.send_response(404)
            self.end_headers()

    def handle_api_status(self):
        """Returns the current progress of the disk scanner."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        data = {
            "is_scanning": SCANNER.is_scanning,
            "scanned_count": SCANNER.scanned_count,
            "root_id": str(id(SCANNER.root_node)) if SCANNER.root_node else None,
        }
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def handle_api_node(self, query_string):
        """Retrieves metadata and chart data for a specific directory tree node."""
        query = parse_qs(query_string)
        node_id = query.get("id", [None])[0]

        with SCANNER.lock:
            node = SCANNER.nodes_map.get(node_id)

        if not node:
            self.send_response(404)
            self.end_headers()
            return

        chart_data = helpers.get_chart_data(node, 0, 2).get("children", [])

        list_data = []
        with node.lock:
            sorted_children = sorted(node.children, key=lambda x: x.size, reverse=True)
        for child in sorted_children:
            list_data.append(
                {
                    "id": str(id(child)),
                    "name": child.name,
                    "size": child.size,
                    "is_dir": child.is_dir,
                    "path": child.path,
                }
            )

        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {
                    "id": str(id(node)),
                    "name": node.name,
                    "path": node.path,
                    "size": node.size,
                    "parent_id": str(id(node.parent)) if node.parent else None,
                    "chart_data": chart_data,
                    "list_data": list_data,
                }
            ).encode("utf-8")
        )

    def handle_api_dupes_status(self):
        """Returns the progress and results of the duplicate finder."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        data = {
            "is_running": DUPE_FINDER.is_running,
            "progress": int(DUPE_FINDER.progress),
            "total": int(DUPE_FINDER.total),
            "results": DUPE_FINDER.results,
        }
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def handle_api_settings(self):
        """Returns user settings."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        data = {"update_path": "", "version": version.VERSION}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                    config = json.load(config_file)
                    data["update_path"] = config.get("update_path", "")
            except (OSError, json.JSONDecodeError):
                pass
        self.wfile.write(json.dumps(data).encode("utf-8"))

    def handle_api_update_check(self):
        """Checks the remote update path for a newer software version."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        result = {"update_available": False, "latest_version": version.VERSION}
        try:
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                    config = json.load(config_file)
                    upath = config.get("update_path", "")
                    if upath and os.path.exists(upath):
                        info_file = os.path.join(upath, "update_info.json")
                        if os.path.exists(info_file):
                            with open(info_file, "r", encoding="utf-8") as u_file:
                                u_info = json.load(u_file)
                                if (
                                    u_info.get("latest_version", version.VERSION)
                                    > version.VERSION
                                ):
                                    result["update_available"] = True
                                    result.update(u_info)
        except (OSError, json.JSONDecodeError):
            pass
        self.wfile.write(json.dumps(result).encode("utf-8"))

    def handle_api_update_status(self):
        """Polls the current state of a running update operation."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {"state": UpdateState.state, "message": UpdateState.message}
            ).encode("utf-8")
        )

    def do_POST(self):  # pylint: disable=invalid-name
        """Handles all incoming HTTP POST requests."""
        parsed_url = urlparse(self.path)

        match parsed_url.path:
            case "/api/select_dir":
                self.handle_post_select_dir()
            case "/api/dupes/start":
                self.handle_post_dupes_start()
            case "/api/cancel_scan":
                self.handle_post_cancel_scan()
            case "/api/favorites":
                self.handle_post_favorites()
            case "/api/delete":
                self.handle_post_delete()
            case "/api/reveal":
                self.handle_post_reveal()
            case "/api/settings":
                self.handle_post_settings()
            case "/api/update/apply":
                self.handle_post_update_apply()
            case _:
                self.send_response(404)
                self.end_headers()

    def handle_post_select_dir(self):
        """Initiates a disk scan."""
        content_length = int(self.headers.get("Content-Length", 0))
        path = None
        if content_length > 0:
            try:
                body = self.rfile.read(content_length).decode("utf-8")
                data = json.loads(body)
                path = data.get("path")
            except (OSError, json.JSONDecodeError):
                pass

        if not path:
            path = helpers.get_native_directory()

        if path and os.path.exists(path):
            SCANNER.start_scan(path)
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps({"status": "scanning", "path": path}).encode("utf-8")
            )
        else:
            self.send_response(400)
            self.end_headers()

    def handle_post_dupes_start(self):
        """Triggers the background duplicate finding engine."""
        DUPE_FINDER.start()
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": "started"}).encode("utf-8"))

    def handle_post_cancel_scan(self):
        """Signals the background scanner to abort prematurely."""
        SCANNER.cancel_scan()
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": "cancelled"}).encode("utf-8"))

    def handle_post_favorites(self):
        """Adds or removes a network path from the user's favorites list."""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        data = json.loads(body)

        config = {"favorites": []}
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                config = json.load(config_file)

        if data.get("action") == "add":
            config["favorites"].append(
                {"name": data.get("name"), "path": data.get("path")}
            )
        elif data.get("action") == "remove":
            config["favorites"] = [
                f for f in config.get("favorites", []) if f["path"] != data.get("path")
            ]

        with open(CONFIG_FILE, "w", encoding="utf-8") as config_file:
            json.dump(config, config_file)

        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": True}).encode("utf-8"))

    def handle_post_delete(self):
        """Moves files/directories to the OS recycle bin or permanently deletes them."""
        content_length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(content_length).decode("utf-8"))

        ids_to_delete = body.get("ids", [])
        permanent = body.get("permanent", False)

        success = True
        for n_id in ids_to_delete:
            with SCANNER.lock:
                node = SCANNER.nodes_map.get(n_id)

            if not node or not os.path.exists(node.path):
                continue

            try:
                if permanent or not SEND2TRASH_AVAILABLE:
                    if node.is_dir:
                        shutil.rmtree(node.path)
                    else:
                        os.remove(node.path)
                else:
                    send2trash(node.path)

                if node.parent:
                    node.parent.add_size(-node.size)
                    with node.parent.lock:
                        if node in node.parent.children:
                            node.parent.children.remove(node)
            except OSError:
                success = False

        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": success}).encode("utf-8"))

    def handle_post_reveal(self):
        """Opens the host OS file explorer and selects the specified file."""
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length > 0:
            body = self.rfile.read(content_length).decode("utf-8")
            data = json.loads(body)
            path = data.get("path")

            if path and os.path.exists(path):
                try:
                    if sys.platform == "win32":
                        subprocess.run(
                            ["explorer", "/select,", os.path.normpath(path)],
                            check=False,
                        )
                    elif sys.platform == "darwin":
                        subprocess.run(["open", "-R", path], check=False)
                    else:
                        subprocess.run(["xdg-open", os.path.dirname(path)], check=False)
                except OSError:
                    pass

        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": True}).encode("utf-8"))

    def handle_post_settings(self):
        """Saves user settings."""
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length > 0:
            body = self.rfile.read(content_length).decode("utf-8")
            data = json.loads(body)
            update_path = data.get("update_path")
            config = {}
            if os.path.exists(CONFIG_FILE):
                try:
                    with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                        config = json.load(config_file)
                except (OSError, json.JSONDecodeError):
                    pass
            config["update_path"] = update_path
            with open(CONFIG_FILE, "w", encoding="utf-8") as config_file:
                json.dump(config, config_file)
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": True}).encode("utf-8"))

    def handle_post_update_apply(self):
        """Initiates the multi-stage auto-update sequence in a background thread."""
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": True}).encode("utf-8"))

        UpdateState.state = "starting"
        UpdateState.message = "Starting update process..."

        thread = threading.Thread(target=self.perform_update, daemon=True)
        thread.start()

    def _apply_installer_update(self, dest_file, temp_dir, upath):
        """Applies an installer based update."""
        UpdateState.state = "installing"
        UpdateState.message = "Installing the update..."
        time.sleep(1)

        UpdateState.state = "restarting"
        UpdateState.message = "Restarting the application..."
        time.sleep(3)

        current_exe = sys.executable
        exe_basename = os.path.basename(current_exe)
        if getattr(sys, "frozen", False):
            launch_cmd = f'explorer.exe "{current_exe}"'
        else:
            main_script = os.path.abspath(sys.argv[0])
            launch_cmd = f'start "" "{current_exe}" "{main_script}"'

        bat_path = os.path.join(temp_dir, "update_installer.bat")
        bat_content = f"""@echo off
timeout /t 2 /nobreak > NUL
taskkill /IM "{exe_basename}" /F > NUL 2>&1
start /wait "" "{dest_file}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /UPDATEPATH="{upath}"
{launch_cmd}
del "%~f0"
"""
        with open(bat_path, "w", encoding="utf-8") as bat_file:
            bat_file.write(bat_content)

        # 0x00000008 is DETACHED_PROCESS
        # pylint: disable=consider-using-with
        subprocess.Popen(["cmd.exe", "/c", bat_path], creationflags=0x00000008)
        os._exit(0)

    def _apply_executable_update(self, dest_file, temp_dir):
        """Applies an executable based update."""
        UpdateState.state = "installing"
        UpdateState.message = "Installing the update..."
        time.sleep(1)

        current_exe = sys.executable
        if getattr(sys, "frozen", False):
            old_exe = current_exe.replace(".exe", "_old.exe")
            if os.path.exists(old_exe):
                try:
                    os.remove(old_exe)
                except OSError:
                    pass

            os.rename(current_exe, old_exe)
            shutil.copy2(dest_file, current_exe)

            UpdateState.state = "restarting"
            UpdateState.message = "Restarting the application..."
            time.sleep(3)

            bat_path = os.path.join(temp_dir, "update_executable.bat")
            exe_basename = os.path.basename(current_exe)
            old_basename = os.path.basename(old_exe)
            bat_content = f"""@echo off
timeout /t 2 /nobreak > NUL
taskkill /IM "{exe_basename}" /F > NUL 2>&1
taskkill /IM "{old_basename}" /F > NUL 2>&1
del "{old_exe}" > NUL 2>&1
explorer.exe "{current_exe}"
del "%~f0"
"""
            with open(bat_path, "w", encoding="utf-8") as bat_file:
                bat_file.write(bat_content)

            # pylint: disable=consider-using-with
            subprocess.Popen(
                ["cmd.exe", "/c", bat_path], creationflags=0x00000008
            )
            os._exit(0)
        else:
            UpdateState.state = "error"
            UpdateState.message = "Not running as frozen executable."

    def _apply_folder_update(self, dest_file, temp_dir):
        """Applies a folder based update."""
        UpdateState.state = "installing"
        UpdateState.message = "Installing the update..."
        time.sleep(1)

        extract_dir = os.path.join(
            temp_dir, "filedestroyer_update_" + str(int(time.time()))
        )
        os.makedirs(extract_dir, exist_ok=True)

        with zipfile.ZipFile(dest_file, "r") as zip_ref:
            zip_ref.extractall(extract_dir)

        UpdateState.state = "restarting"
        UpdateState.message = "Restarting the application..."
        time.sleep(3)

        current_dir = os.getcwd()

        bat_path = os.path.join(temp_dir, "update_filedestroyer.bat")
        bat_content = f"""@echo off
timeout /t 2 /nobreak > nul
xcopy /s /y /e "{extract_dir}\\*" "{current_dir}\\"
cd /d "{current_dir}"
if exist run.bat (
    start run.bat
) else (
    start python main.py
)
del "%~f0"
"""
        with open(bat_path, "w", encoding="utf-8") as bat_file:
            bat_file.write(bat_content)

        # pylint: disable=consider-using-with
        subprocess.Popen(["cmd.exe", "/c", bat_path], creationflags=0x00000008)
        os._exit(0)

    def perform_update(self): # pylint: disable=too-many-statements
        """Background worker function that orchestrates the complex application auto-update process."""
        UpdateState.state = "downloading"
        UpdateState.message = "Downloading the update..."

        config = {}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                    config = json.load(config_file)
            except (OSError, json.JSONDecodeError):
                pass

        upath = config.get("update_path", "")
        if not upath or not os.path.exists(upath):
            UpdateState.state = "error"
            UpdateState.message = "Invalid update path."
            return

        info_file = os.path.join(upath, "update_info.json")
        if not os.path.exists(info_file):
            UpdateState.state = "error"
            UpdateState.message = "update_info.json not found."
            return

        with open(info_file, "r", encoding="utf-8") as u_file:
            u_info = json.load(u_file)

        update_type = u_info.get("update_type", "installer")
        file_name = u_info.get("file")
        if not file_name:
            UpdateState.state = "error"
            UpdateState.message = "No file specified in update_info.json."
            return

        source_file = os.path.join(upath, file_name)
        if not os.path.exists(source_file):
            UpdateState.state = "error"
            UpdateState.message = "Update file not found on network share."
            return

        temp_dir = tempfile.gettempdir()
        dest_file = os.path.join(temp_dir, file_name)

        def download_with_progress(src, dst):
            total_size = os.path.getsize(src)
            copied = 0
            with open(src, "rb") as f_in, open(dst, "wb") as f_out:
                while True:
                    chunk = f_in.read(1024 * 1024)
                    if not chunk:
                        break
                    f_out.write(chunk)
                    copied += len(chunk)
                    if total_size > 0:
                        percent = int((copied / total_size) * 100)
                        UpdateState.message = f"Downloading the update... {percent}%"
            shutil.copystat(src, dst)

        try:
            download_with_progress(source_file, dest_file)
            if update_type == "installer":
                self._apply_installer_update(dest_file, temp_dir, upath)
            elif update_type == "executable":
                self._apply_executable_update(dest_file, temp_dir)
            elif update_type == "folder":
                self._apply_folder_update(dest_file, temp_dir)
        except Exception as e: # pylint: disable=broad-exception-caught
            UpdateState.state = "error"
            UpdateState.message = f"Error: {e}"

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        """Overrides BaseHTTPRequestHandler logging to suppress verbose stdout logging."""
