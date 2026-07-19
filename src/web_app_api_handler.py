"""
Module defining the REST API and static file server for the frontend UI.

This module provides a Flask app that bridges the JavaScript frontend with the Python backend. It handles:
- Serving static HTML, CSS, JS, and image assets.
- Routing REST API requests.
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

from flask import Flask, request, jsonify, render_template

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


class UpdateState:  # pylint: disable=too-few-public-methods
    """Holds state for the auto-updater."""

    state = "idle"
    message = ""


template_dir = helpers.get_asset_path(os.path.join("static", "templates"))
static_dir = helpers.get_asset_path("static")

# Create the Flask application
app = Flask(__name__, template_folder=template_dir, static_folder=static_dir, static_url_path="/static")


@app.route("/", methods=["GET"])
def handle_index():
    """Serves the main application HTML (layout.html)."""
    return render_template("layout.html")


def _get_win_drives():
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


def _get_mac_drives():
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


def _get_linux_drives():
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


def _get_favorite_drives():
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


@app.route("/api/drives", methods=["GET"])
def handle_api_drives():
    """Enumerates available OS drives and saved network favorites."""
    if sys.platform == "win32":
        drives = _get_win_drives()
    elif sys.platform == "darwin":
        drives = _get_mac_drives()
    else:
        drives = _get_linux_drives()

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

    drives.extend(_get_favorite_drives())
    return jsonify(drives)


@app.route("/api/status", methods=["GET"])
def handle_api_status():
    """Returns the current progress of the disk scanner."""
    data = {
        "is_scanning": SCANNER.is_scanning,
        "scanned_count": SCANNER.scanned_count,
        "root_id": str(id(SCANNER.root_node)) if SCANNER.root_node else None,
    }
    return jsonify(data)


@app.route("/api/node", methods=["GET"])
def handle_api_node():
    """Retrieves metadata and chart data for a specific directory tree node."""
    node_id = request.args.get("id")

    with SCANNER.lock:
        node = SCANNER.nodes_map.get(node_id)

    if not node:
        return jsonify({"error": "Node not found"}), 404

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

    return jsonify(
        {
            "id": str(id(node)),
            "name": node.name,
            "path": node.path,
            "size": node.size,
            "parent_id": str(id(node.parent)) if node.parent else None,
            "chart_data": chart_data,
            "list_data": list_data,
        }
    )


@app.route("/api/dupes/status", methods=["GET"])
def handle_api_dupes_status():
    """Returns the progress and results of the duplicate finder."""
    data = {
        "is_running": DUPE_FINDER.is_running,
        "progress": int(DUPE_FINDER.progress),
        "total": int(DUPE_FINDER.total),
        "results": DUPE_FINDER.results,
    }
    return jsonify(data)


@app.route("/api/settings", methods=["GET"])
def handle_api_settings_get():
    """Returns user settings."""
    data = {"update_path": "", "version": version.VERSION}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                config = json.load(config_file)
                data["update_path"] = config.get("update_path", "")
        except (OSError, json.JSONDecodeError):
            pass
    return jsonify(data)


@app.route("/api/update/check", methods=["GET"])
def handle_api_update_check():
    """Checks the remote update path for a newer software version."""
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
    return jsonify(result)


@app.route("/api/update/status", methods=["GET"])
def handle_api_update_status():
    """Polls the current state of a running update operation."""
    return jsonify({"state": UpdateState.state, "message": UpdateState.message})


@app.route("/api/select_dir", methods=["POST"])
def handle_post_select_dir():
    """Initiates a disk scan."""
    path = None
    if request.is_json:
        data = request.get_json()
        path = data.get("path")

    if not path:
        path = helpers.get_native_directory()

    if path and os.path.exists(path):
        SCANNER.start_scan(path)
        return jsonify({"status": "scanning", "path": path})
    return jsonify({"error": "Invalid path"}), 400


@app.route("/api/dupes/start", methods=["POST"])
def handle_post_dupes_start():
    """Triggers the background duplicate finding engine."""
    DUPE_FINDER.start()
    return jsonify({"status": "started"})


@app.route("/api/cancel_scan", methods=["POST"])
def handle_post_cancel_scan():
    """Signals the background scanner to abort prematurely."""
    SCANNER.cancel_scan()
    return jsonify({"status": "cancelled"})


@app.route("/api/favorites", methods=["POST"])
def handle_post_favorites():
    """Adds or removes a network path from the user's favorites list."""
    if not request.is_json:
        return jsonify({"success": False}), 400
    data = request.get_json()

    config = {"favorites": []}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as config_file:
                config = json.load(config_file)
        except (OSError, json.JSONDecodeError):
            pass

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

    return jsonify({"success": True})


@app.route("/api/delete", methods=["POST"])
def handle_post_delete():
    """Moves files/directories to the OS recycle bin or permanently deletes them."""
    if not request.is_json:
        return jsonify({"success": False}), 400
    body = request.get_json()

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

    return jsonify({"success": success})


@app.route("/api/reveal", methods=["POST"])
def handle_post_reveal():
    """Opens the host OS file explorer and selects the specified file."""
    if not request.is_json:
        return jsonify({"success": False}), 400
    data = request.get_json()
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

    return jsonify({"success": True})


@app.route("/api/settings", methods=["POST"])
def handle_post_settings():
    """Saves user settings."""
    if not request.is_json:
        return jsonify({"success": False}), 400
    data = request.get_json()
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

    return jsonify({"success": True})


@app.route("/api/update/apply", methods=["POST"])
def handle_post_update_apply():
    """Initiates the multi-stage auto-update sequence in a background thread."""
    UpdateState.state = "starting"
    UpdateState.message = "Starting update process..."

    thread = threading.Thread(target=perform_update, daemon=True)
    thread.start()

    return jsonify({"success": True})


def _apply_installer_update(dest_file, temp_dir, upath):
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


def _apply_executable_update(dest_file, temp_dir):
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


def _apply_folder_update(dest_file, temp_dir):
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


def perform_update(): # pylint: disable=too-many-statements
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
            _apply_installer_update(dest_file, temp_dir, upath)
        elif update_type == "executable":
            _apply_executable_update(dest_file, temp_dir)
        elif update_type == "folder":
            _apply_folder_update(dest_file, temp_dir)
    except OSError as e:
        UpdateState.state = "error"
        UpdateState.message = f"Update failed: {e}"
