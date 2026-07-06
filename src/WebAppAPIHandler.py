import os
import json
import shutil
import sys
import subprocess
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler
from src import DiskScanner, DuplicateFinder
from src import helpers

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

scanner = DiskScanner.DiskScanner()
dupe_finder = DuplicateFinder.DuplicateFinder(scanner)

class WebAppAPIHandler(BaseHTTPRequestHandler):
    

    def do_GET(self):
        parsed_url = urlparse(self.path)
        filepath = helpers.get_asset_path(os.path.join('static', 'html', 'base.html'))
        
        if parsed_url.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            with open(filepath, 'rb') as f:
                    self.wfile.write(f.read())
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

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed_url = urlparse(self.path)
        
        if parsed_url.path == '/api/select_dir':
            directory = helpers.get_native_directory()
            
            if directory:
                scanner.start_scan(directory)
                status = "scanning"
            else:
                status = "canceled"
                
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"status": status}).encode('utf-8'))
            return
            
        elif parsed_url.path == '/api/dupes/start':
            dupe_finder.start()
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({"status": "started"}).encode('utf-8'))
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

    def log_message(self, format, *args):
        pass