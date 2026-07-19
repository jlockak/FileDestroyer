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
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler
from jinja2 import Environment, FileSystemLoader

from src import DiskScanner, DuplicateFinder
from src import helpers
from src import version

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

appdata = os.environ.get('APPDATA', os.path.expanduser('~'))
config_dir = os.path.join(appdata, 'FileDestroyer')
os.makedirs(config_dir, exist_ok=True)
CONFIG_FILE = os.path.join(config_dir, "disk_analyzer_config.json")
scanner = DiskScanner.DiskScanner()
dupe_finder = DuplicateFinder.DuplicateFinder(scanner)
update_status = {"state": "idle", "message": ""}

class WebAppAPIHandler(BaseHTTPRequestHandler):
    """
    Custom HTTP request handler for the FileDestroyer backend.

    This class extends Python's built-in `BaseHTTPRequestHandler` to provide routing 
    logic for both static file serving and RESTful API endpoints. Since the HTTP 
    server runs in a dedicated background thread, all methods here are executed 
    concurrently alongside the main PyWebView UI thread.
    """
    def do_GET(self):
        """
        Handles all incoming HTTP GET requests.
        
        Routes:
        - `/`: Serves the main application HTML (base.html).
        - `/static/js/*`: Serves JavaScript files.
        - `/static/images/*`: Serves image assets (SVGs, PNGs, etc.).
        - `/api/drives`: Enumerates available OS drives and saved network favorites.
        - `/api/status`: Returns the current progress of the disk scanner.
        - `/api/node`: Retrieves metadata and chart data for a specific directory tree node.
        - `/api/dupes/status`: Returns the progress and results of the duplicate finder.
        - `/api/settings`: Returns user settings (e.g., the configured auto-update path).
        - `/api/update/check`: Checks the remote update path for a newer software version.
        - `/api/update/status`: Polls the current state of a running update operation.
        """
        parsed_url = urlparse(self.path)
        filepath = helpers.get_asset_path(os.path.join('static', 'html', 'base.html'))

        # Serve the main Single Page Application (SPA) HTML file using Jinja2
        if parsed_url.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            
            # Setup Jinja2 environment pointing to our modular templates
            template_dir = helpers.get_asset_path(os.path.join('static', 'templates'))
            env = Environment(loader=FileSystemLoader(template_dir))
            template = env.get_template('layout.html')
            
            # Render and send the stitched HTML
            html_content = template.render()
            self.wfile.write(html_content.encode('utf-8'))
            return

        # Updated to serve files specifically out of the /static/js/ sub-directory
        elif parsed_url.path.startswith('/static/js/'):
            filename = os.path.basename(parsed_url.path)
            if filename in ['tailwind.js', 'echarts.min.js', 'tailwindconfig.js', 'application.js']:

                # Reconstruct the proper path with the new sub-directory
                filepath = helpers.get_asset_path(os.path.join('static', 'js', filename))

                if os.path.exists(filepath):
                    self.send_response(200)
                    self.send_header('Content-type', 'application/javascript')
                    self.end_headers()
                    with open(filepath, 'rb') as f:
                        self.wfile.write(f.read())
                    return
                else:
                    print(f"[WARNING] Static asset missing: {filepath}. App will be unstyled if offline.")
                    self.send_response(404)
                    self.end_headers()
                    return

        # <--- UPDATED: GET SYSTEM DRIVES & FAVORITES --->
        elif parsed_url.path == '/api/drives':
            drives = []

            # 1. Fetch Native OS Drives
            if sys.platform == 'win32':
                for letter in string.ascii_uppercase:
                    path = f"{letter}:\\"
                    if os.path.exists(path):
                        try:
                            usage = shutil.disk_usage(path)
                            # Ensure the drive actually has size (ignores empty CD-ROMs)
                            if usage.total > 0:
                                drives.append({"name": f"Local Disk ({letter}:)", "path": path, "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": False})
                        except: pass
            elif sys.platform == 'darwin':
                try:
                    usage = shutil.disk_usage("/")
                    drives.append({"name": "Macintosh HD", "path": "/", "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": False})
                    if os.path.exists("/Volumes"):
                        for vol in os.listdir("/Volumes"):
                            path = os.path.join("/Volumes", vol)
                            if os.path.ismount(path):
                                try:
                                    usage = shutil.disk_usage(path)
                                    drives.append({"name": vol, "path": path, "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": False})
                                except: pass
                except: pass
            else:
                # Linux support
                try:
                    usage = shutil.disk_usage("/")
                    drives.append({"name": "Root File System", "path": "/", "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": False})
                except: pass

            # Failsafe: If no standard drives were accessible, append the OS root automatically
            if not any(d for d in drives if not d.get('is_favorite')):
                try:
                    fallback = os.path.abspath(os.sep)
                    usage = shutil.disk_usage(fallback)
                    drives.append({"name": "Main Drive", "path": fallback, "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": False})
                except: pass

            # 2. Fetch Favorited Network Shares
            try:
                if os.path.exists(CONFIG_FILE):
                    with open(CONFIG_FILE, 'r') as f:
                        config = json.load(f)
                        for fav in config.get('favorites', []):
                            path = fav['path']
                            if os.path.exists(path):
                                usage = shutil.disk_usage(path)
                                drives.append({"name": fav['name'], "path": path, "total": usage.total, "used": usage.used, "free": usage.free, "is_favorite": True, "offline": False})
                            else:
                                # Network share is disconnected
                                drives.append({"name": fav['name'], "path": path, "total": 0, "used": 0, "free": 0, "is_favorite": True, "offline": True})
            except Exception as e:
                print(f"Error loading favorites: {e}")

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(drives).encode('utf-8'))
            return

        # ==========================================
        # Serve Images (like our SVG icon)
        # ==========================================
        elif parsed_url.path.startswith('/static/images/'):
            filename = os.path.basename(parsed_url.path)
            filepath = helpers.get_asset_path(os.path.join('static', 'images', filename))

            if os.path.exists(filepath):
                self.send_response(200)
                # Ensure correct MIME type so the browser renders them properly
                if filename.endswith('.svg'):
                    self.send_header('Content-type', 'image/svg+xml')
                elif filename.endswith('.png'):
                    self.send_header('Content-type', 'image/png')
                elif filename.endswith('.icns') or filename.endswith('.ico'):
                    self.send_header('Content-type', 'image/x-icon')
                else:
                    self.send_header('Content-type', 'application/octet-stream')

                self.end_headers()
                with open(filepath, 'rb') as f:
                    self.wfile.write(f.read())
                return
            else:
                print(f"[WARNING] Image missing: {filepath}")
                self.send_response(404)
                self.end_headers()
                return

        elif parsed_url.path == '/api/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            data = {
                "is_scanning": scanner.is_scanning,
                "scanned_count": scanner.scanned_count,
                "root_id": str(id(scanner.root_node)) if scanner.root_node else None,
            }
            self.wfile.write(json.dumps(data).encode('utf-8'))
            return

        elif parsed_url.path == '/api/node':
            query = parse_qs(parsed_url.query)
            node_id = query.get('id', [None])[0]

            with scanner.lock:
                node = scanner.nodes_map.get(node_id)

            if not node:
                self.send_response(404)
                self.end_headers()
                return

            chart_data = helpers.get_chart_data(node, 0, 2).get('children', [])

            list_data = []
            with node.lock:
                sorted_children = sorted(node.children, key=lambda x: x.size, reverse=True)
            for c in sorted_children:
                list_data.append({
                    "id": str(id(c)),
                    "name": c.name,
                    "size": c.size,
                    "is_dir": c.is_dir,
                    "path": c.path
                })

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                "id": str(id(node)),
                "name": node.name,
                "path": node.path,
                "size": node.size,
                "parent_id": str(id(node.parent)) if node.parent else None,
                "chart_data": chart_data,
                "list_data": list_data
            }).encode('utf-8'))
            return

        elif parsed_url.path == '/api/dupes/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            data = {
                "is_running": dupe_finder.is_running,
                "progress": int(dupe_finder.progress),
                "total": int(dupe_finder.total),
                "results": dupe_finder.results
            }
            self.wfile.write(json.dumps(data).encode('utf-8'))
            return

        elif parsed_url.path == '/api/settings':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            data = {"update_path": "", "version": version.VERSION}
            if os.path.exists(CONFIG_FILE):
                try:
                    with open(CONFIG_FILE, 'r') as f:
                        config = json.load(f)
                        data["update_path"] = config.get("update_path", "")
                except: pass
            self.wfile.write(json.dumps(data).encode('utf-8'))
            return

        elif parsed_url.path == '/api/update/check':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            result = {"update_available": False, "latest_version": version.VERSION}
            try:
                if os.path.exists(CONFIG_FILE):
                    with open(CONFIG_FILE, 'r') as f:
                        config = json.load(f)
                        upath = config.get("update_path", "")
                        if upath and os.path.exists(upath):
                            info_file = os.path.join(upath, "update_info.json")
                            if os.path.exists(info_file):
                                with open(info_file, 'r') as u_f:
                                    u_info = json.load(u_f)
                                    # Simple string compare (assumes x.y.z format)
                                    if u_info.get("latest_version", version.VERSION) > version.VERSION:
                                        result["update_available"] = True
                                        result.update(u_info)
            except Exception as e:
                print(f"Error checking update: {e}")
            self.wfile.write(json.dumps(result).encode('utf-8'))
            return

        elif parsed_url.path == '/api/update/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(update_status).encode('utf-8'))
            return

        # Fallback for unrecognized routes
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        """
        Handles all incoming HTTP POST requests.
        
        Routes:
        - `/api/select_dir`: Initiates a disk scan. Opens an OS folder picker if no path is provided.
        - `/api/dupes/start`: Triggers the background duplicate finding engine.
        - `/api/cancel_scan`: Signals the background scanner to abort prematurely.
        - `/api/favorites`: Adds or removes a network path from the user's favorites list.
        - `/api/delete`: Moves files/directories to the OS recycle bin or permanently deletes them.
        - `/api/reveal`: Opens the host OS file explorer and selects the specified file.
        - `/api/settings`: Saves user settings (e.g., configuring the auto-update path).
        - `/api/update/apply`: Initiates the multi-stage auto-update sequence in a background thread.
        """
        parsed_url = urlparse(self.path)

        if parsed_url.path == '/api/select_dir':
            content_length = int(self.headers.get('Content-Length', 0))
            path = None

            # Try to grab the specific path sent by clicking a drive card
            if content_length > 0:
                try:
                    body = self.rfile.read(content_length).decode('utf-8')
                    data = json.loads(body)
                    path = data.get('path')
                except Exception as e:
                    print(f"Error parsing path payload: {e}")

            # If no path was provided, fallback to the OS native dialog picker
            if not path:
                path = helpers.get_native_directory()

            if path and os.path.exists(path):
                scanner.start_scan(path)
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "scanning", "path": path}).encode('utf-8'))
            else:
                self.send_response(400)
                self.end_headers()
            return

        elif parsed_url.path == '/api/dupes/start':
            dupe_finder.start()
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"status": "started"}).encode('utf-8'))
            return

        elif parsed_url.path == '/api/cancel_scan':
            scanner.cancel_scan()
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"status": "cancelled"}).encode('utf-8'))
            return

        elif parsed_url.path == '/api/select_dir':
            content_length = int(self.headers.get('Content-Length', 0))
            path = None

            # If the frontend sent a specific path (clicked a drive card)
            if content_length > 0:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                path = data.get('path')

            # If no path provided, use the OS native dialog picker
            if not path:
                path = helpers.get_native_directory()

            if path and os.path.exists(path):
                scanner.start_scan(path)
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "scanning", "path": path}).encode('utf-8'))
            else:
                self.send_response(400)
                self.end_headers()
            return

        # <--- NEW: SAVE FAVORITES --->
        elif parsed_url.path == '/api/favorites':
            content_length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(content_length).decode('utf-8')
            data = json.loads(body)

            config = {'favorites': []}
            if os.path.exists(CONFIG_FILE):
                with open(CONFIG_FILE, 'r') as f:
                    config = json.load(f)

            if data.get('action') == 'add':
                config['favorites'].append({"name": data.get('name'), "path": data.get('path')})
            elif data.get('action') == 'remove':
                config['favorites'] = [f for f in config.get('favorites', []) if f['path'] != data.get('path')]

            with open(CONFIG_FILE, 'w') as f:
                json.dump(config, f)

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return

        elif parsed_url.path == '/api/delete':
            content_length = int(self.headers['Content-Length'])
            body = json.loads(self.rfile.read(content_length))

            ids_to_delete = body.get('ids', [])
            permanent = body.get('permanent', False)

            success = True
            for n_id in ids_to_delete:
                with scanner.lock:
                    node = scanner.nodes_map.get(n_id)

                if not node or not os.path.exists(node.path): continue

                try:
                    if permanent or not SEND2TRASH_AVAILABLE:
                        if node.is_dir: shutil.rmtree(node.path)
                        else: os.remove(node.path)
                    else:
                        send2trash(node.path)

                    if node.parent:
                        node.parent.add_size(-node.size)
                        with node.parent.lock:
                            if node in node.parent.children:
                                node.parent.children.remove(node)
                except Exception:
                    success = False

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": success}).encode('utf-8'))
            return

        elif parsed_url.path == '/api/reveal':
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length > 0:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                path = data.get('path')

                if path and os.path.exists(path):
                    try:
                        if sys.platform == 'win32':
                            # Windows: Opens Explorer and selects the specific file
                            subprocess.run(['explorer', '/select,', os.path.normpath(path)])
                        elif sys.platform == 'darwin':
                            # macOS: Opens Finder and reveals the specific file
                            subprocess.run(['open', '-R', path])
                        else:
                            # Linux fallback: Opens the directory containing the file
                            subprocess.run(['xdg-open', os.path.dirname(path)])
                    except Exception as e:
                        print(f"Error revealing path {path}: {e}")

            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return
        elif parsed_url.path == '/api/settings':
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length > 0:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                update_path = data.get('update_path')
                config = {}
                if os.path.exists(CONFIG_FILE):
                    try:
                        with open(CONFIG_FILE, 'r') as f:
                            config = json.load(f)
                    except: pass
                config["update_path"] = update_path
                with open(CONFIG_FILE, 'w') as f:
                    json.dump(config, f)
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return

        elif parsed_url.path == '/api/update/apply':
            # Acknowledge the update request immediately so the frontend can start polling /api/update/status
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            
            def perform_update():
                """
                Background worker function that orchestrates the complex application auto-update process.
                
                This function supports three distinct update delivery mechanisms defined in `update_info.json`:
                1. 'installer' (Recommended): Downloads an InnoSetup executable, kills the current app, runs the installer silently, and restarts.
                2. 'executable' (Legacy): Downloads a raw PyInstaller binary, renames the active executable to '*_old.exe', 
                                          swaps in the new binary, kills lingering PyWebView CEF subprocesses, and restarts.
                3. 'folder' (Dev/Source): Downloads a zip archive of source code, extracts it over the current directory, and restarts.
                """
                global update_status
                update_status["state"] = "downloading"
                update_status["message"] = "Downloading the update..."
                
                # Read config to get network path
                config = {}
                if os.path.exists(CONFIG_FILE):
                    try:
                        with open(CONFIG_FILE, 'r') as f:
                            config = json.load(f)
                    except: pass
                
                upath = config.get("update_path", "")
                if not upath or not os.path.exists(upath):
                    update_status["state"] = "error"
                    update_status["message"] = "Invalid update path."
                    return
                    
                info_file = os.path.join(upath, "update_info.json")
                if not os.path.exists(info_file):
                    update_status["state"] = "error"
                    update_status["message"] = "update_info.json not found."
                    return
                    
                with open(info_file, 'r') as u_f:
                    u_info = json.load(u_f)
                    
                update_type = u_info.get("update_type", "installer")
                file_name = u_info.get("file")
                if not file_name:
                    update_status["state"] = "error"
                    update_status["message"] = "No file specified in update_info.json."
                    return
                    
                source_file = os.path.join(upath, file_name)
                if not os.path.exists(source_file):
                    update_status["state"] = "error"
                    update_status["message"] = "Update file not found on network share."
                    return
                    
                import tempfile
                temp_dir = tempfile.gettempdir()
                dest_file = os.path.join(temp_dir, file_name)
                
                def download_with_progress(src, dst):
                    total_size = os.path.getsize(src)
                    copied = 0
                    with open(src, 'rb') as f_in, open(dst, 'wb') as f_out:
                        while True:
                            chunk = f_in.read(1024 * 1024)
                            if not chunk:
                                break
                            f_out.write(chunk)
                            copied += len(chunk)
                            if total_size > 0:
                                percent = int((copied / total_size) * 100)
                                update_status["message"] = f"Downloading the update... {percent}%"
                    shutil.copystat(src, dst)
                
                try:
                    if update_type == "installer":
                        download_with_progress(source_file, dest_file)
                        update_status["state"] = "installing"
                        update_status["message"] = "Installing the update..."
                        time.sleep(1) # Give UI a moment to update
                        
                        update_status["state"] = "restarting"
                        update_status["message"] = "Restarting the application..."
                        time.sleep(3) # Give UI plenty of time to hit the final step
                        
                        current_exe = sys.executable
                        exe_basename = os.path.basename(current_exe)
                        if getattr(sys, 'frozen', False):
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
                        with open(bat_path, "w") as b_f:
                            b_f.write(bat_content)
                            
                        # Run the batch file completely detached
                        DETACHED_PROCESS = 0x00000008
                        subprocess.Popen(['cmd.exe', '/c', bat_path], creationflags=DETACHED_PROCESS)
                        os._exit(0)
                        
                    elif update_type == "executable":
                        download_with_progress(source_file, dest_file) # copy to temp first as "downloading" phase
                        
                        update_status["state"] = "installing"
                        update_status["message"] = "Installing the update..."
                        time.sleep(1)
                        
                        # Rename current executable to _old.exe
                        current_exe = sys.executable
                        if getattr(sys, 'frozen', False):
                            old_exe = current_exe.replace(".exe", "_old.exe")
                            if os.path.exists(old_exe):
                                try: os.remove(old_exe)
                                except: pass
                                
                            os.rename(current_exe, old_exe)
                            shutil.copy2(dest_file, current_exe)
                            
                            update_status["state"] = "restarting"
                            update_status["message"] = "Restarting the application..."
                            time.sleep(3) # Give UI plenty of time to hit the final step
                            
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
                            with open(bat_path, "w") as b_f:
                                b_f.write(bat_content)
                                
                            DETACHED_PROCESS = 0x00000008
                            subprocess.Popen(['cmd.exe', '/c', bat_path], creationflags=DETACHED_PROCESS)
                            os._exit(0)
                        else:
                            update_status["state"] = "error"
                            update_status["message"] = "Not running as frozen executable."
                            return
                            
                    elif update_type == "folder":
                        import zipfile
                        download_with_progress(source_file, dest_file) # copy to temp as "downloading" phase
                        
                        update_status["state"] = "installing"
                        update_status["message"] = "Installing the update..."
                        time.sleep(1)
                        
                        # Extract zip to temp dir
                        extract_dir = os.path.join(temp_dir, "filedestroyer_update_" + str(int(time.time())))
                        os.makedirs(extract_dir, exist_ok=True)
                        
                        # Assume dest_file is a zip
                        with zipfile.ZipFile(dest_file, 'r') as zip_ref:
                            zip_ref.extractall(extract_dir)
                            
                        update_status["state"] = "restarting"
                        update_status["message"] = "Restarting the application..."
                        time.sleep(3) # Give UI plenty of time to hit the final step
                        
                        current_dir = os.getcwd()
                        
                        # Create a batch script to do the copy and restart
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
                        with open(bat_path, 'w') as f:
                            f.write(bat_content)
                            
                        # Detached process creation flag for Windows (0x00000008)
                        DETACHED_PROCESS = 0x00000008
                        subprocess.Popen(['cmd.exe', '/c', bat_path], creationflags=DETACHED_PROCESS)
                        os._exit(0)
                except Exception as e:
                    print(f"Update error: {e}")
                    update_status["state"] = "error"
                    update_status["message"] = f"Error: {e}"
            
            # Reset status
            global update_status
            update_status = {"state": "starting", "message": "Starting update process..."}
            
            # Run the update orchestrator in a background daemon thread 
            # so we don't freeze the HTTP server or block the current API response.
            t = threading.Thread(target=perform_update, daemon=True)
            t.start()
            return

    def log_message(self, format, *args):
        """
        Overrides the BaseHTTPRequestHandler logging method to suppress verbose 
        stdout logging for every single HTTP request (which clutters the console).
        """
        pass