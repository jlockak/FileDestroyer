"""
Module defining the REST API and static file server for the frontend UI.

This module provides a Flask app that bridges the JavaScript frontend with the Python backend. It handles:
- Serving static HTML, CSS, JS, and image assets.
- Routing REST API requests.
- Managing the complex, multi-stage application auto-update process.
"""

import os
import sys
import time
import json
import shutil
import logging
import zipfile
import tempfile
import threading

from flask import Flask, request, jsonify, render_template, send_from_directory

from src import disk_scanner, duplicate_finder, update_manager, os_utils, empty_dir_scanner
from src import helpers
from src import version

logger = logging.getLogger(__name__)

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
# Initialize our background worker engines
SCANNER = disk_scanner.DiskScanner()
DUPE_FINDER = duplicate_finder.DuplicateFinder(SCANNER)
UPDATE_MANAGER = update_manager.UpdateManager(CONFIG_FILE)
EMPTY_DIR_SCANNER = empty_dir_scanner.EmptyDirScanner()

template_dir = helpers.get_asset_path(os.path.join("static", "templates"))
static_dir = helpers.get_asset_path("static")

# Create the Flask application
app = Flask(__name__, template_folder=template_dir, static_folder=static_dir, static_url_path="/static")


@app.route('/favicon.ico')
def favicon():
    """Serves the application icon as the favicon."""
    return send_from_directory(helpers.get_asset_path(os.path.join('static', 'images')),
                               'icon.ico', mimetype='image/vnd.microsoft.icon')

@app.route("/", methods=["GET"])
def handle_index():
    """Serves the main application HTML (layout.html)."""
    return render_template("layout.html")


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
    drives = os_utils.get_drives()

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
        "categories": dict(SCANNER.file_categories),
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
                            latest_ver = u_info.get("latest_version", version.VERSION)
                            def parse_version(v):
                                return tuple(map(int, str(v).split(".")))
                            if parse_version(latest_ver) > parse_version(version.VERSION):
                                result["update_available"] = True
                                result.update(u_info)
    except (OSError, json.JSONDecodeError):
        pass
    return jsonify(result)


@app.route("/api/update/status", methods=["GET"])
def handle_api_update_status():
    """Polls the current state of a running update operation."""
    return jsonify(UPDATE_MANAGER.get_state())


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


@app.route("/api/empty_dirs/start", methods=["POST"])
def handle_post_empty_dirs_start():
    """Triggers the background empty directory scan."""
    data = request.get_json() if request.is_json else {}
    path = data.get("path")
    if not path:
        path = helpers.get_native_directory()

    if path and os.path.exists(path):
        EMPTY_DIR_SCANNER.start(path)
        return jsonify({"status": "scanning", "path": path})
    return jsonify({"error": "Invalid path"}), 400


@app.route("/api/empty_dirs/status", methods=["GET"])
def handle_get_empty_dirs_status():
    """Gets the status of the empty directory scan."""
    with EMPTY_DIR_SCANNER.lock:
        return jsonify({
            "is_scanning": EMPTY_DIR_SCANNER.is_scanning,
            "scanned_count": EMPTY_DIR_SCANNER.scanned_count,
            "results": EMPTY_DIR_SCANNER.results
        })


@app.route("/api/empty_dirs/cancel", methods=["POST"])
def handle_post_empty_dirs_cancel():
    """Cancels the empty directory scan."""
    EMPTY_DIR_SCANNER.cancel()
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

    os_utils.reveal_file_in_explorer(path)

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
    UPDATE_MANAGER.start_update()
    return jsonify({"success": True})


@app.route("/api/heartbeat", methods=["GET", "POST"])
def handle_api_heartbeat():
    """Receives heartbeat from the frontend to keep the backend alive in fallback mode."""
    if hasattr(sys.modules[__name__], "update_heartbeat"):
        sys.modules[__name__].update_heartbeat()
    return jsonify({"status": "ok"})


@app.route("/api/update/fallback_live_update", methods=["POST"])
def handle_post_fallback_live_update():
    """Applies a live update directly from the backend and triggers a restart for non-webview clients."""
    dest_file = UPDATE_MANAGER.get_state().get("dest_file")
    if not dest_file or not os.path.exists(dest_file):
        return jsonify({"success": False, "error": "Update file not found."}), 400

    try:
        current_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        temp_dir = tempfile.gettempdir()
        extract_dir = os.path.join(temp_dir, "filedestroyer_update_" + str(int(time.time())))
        os.makedirs(extract_dir, exist_ok=True)

        with zipfile.ZipFile(dest_file, "r") as zip_ref:
            zip_ref.extractall(extract_dir)

        # Overwrite src and static
        shutil.copytree(os.path.join(extract_dir, "src"), os.path.join(current_dir, "src"), dirs_exist_ok=True)
        shutil.copytree(os.path.join(extract_dir, "static"), os.path.join(current_dir, "static"), dirs_exist_ok=True)

        # Trigger restart by exiting with code 42
        def restart_backend():
            time.sleep(1)
            os._exit(42)

        threading.Thread(target=restart_backend).start()

        return jsonify({"success": True})
    except Exception as e:
        logger.error("Fallback live update failed: %s", e)
        return jsonify({"success": False, "error": str(e)}), 500
