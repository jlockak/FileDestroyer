import os
import shutil
import threading
import queue
import json
import time
import socket
import webbrowser
import subprocess
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

def get_asset_path(filename):
    """
    Get absolute path to resource, works for dev and for PyInstaller.
    When PyInstaller bundles the app, it extracts files to a temp folder _MEIPASS.
    """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        # If running as a normal python script, look in the same directory
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    return os.path.join(base_path, filename)

# ==========================================
# 1. FRONTEND: HTML, CSS, JS TEMPLATE
# ==========================================
# NOTE: CDN links replaced with local /static/ routes for airgapped compatibility
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Disk Analyzer Pro</title>
    <!-- Offline Assets -->
    <script src="/static/tailwind.js"></script>
    <script src="/static/echarts.min.js"></script>
    <script>
        tailwind.config = {
            darkMode: 'class',
            theme: {
                extend: {
                    colors: {
                        gray: {
                            850: '#1f2937',
                            900: '#111827',
                            950: '#030712'
                        }
                    }
                }
            }
        }
    </script>
    <style>
        /* Custom scrollbar for modern feel */
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: #4B5563; border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: #6B7280; }
        
        .glass-panel {
            background: rgba(31, 41, 55, 0.7);
            backdrop-filter: blur(10px);
            border-left: 1px solid rgba(255, 255, 255, 0.1);
        }
        
        /* Smooth transitions */
        .list-item-anim { transition: background-color 0.2s ease, transform 0.1s ease; }
        .list-item-anim:active { transform: scale(0.98); }
    </style>
</head>
<body class="bg-gray-950 text-gray-200 h-screen w-screen flex flex-col overflow-hidden font-sans select-none">

    <!-- Top Navigation Bar -->
    <header class="bg-gray-900 border-b border-gray-800 p-4 shadow-lg flex justify-between items-center z-10">
        <div class="flex items-center space-x-3">
            <div class="w-8 h-8 rounded-full bg-gradient-to-tr from-blue-500 to-purple-500 flex items-center justify-center shadow-lg shadow-blue-500/20">
                <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"></path></svg>
            </div>
            <h1 class="text-xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-blue-400 to-purple-400 tracking-wide">Disk Analyzer Pro</h1>
        </div>
        <div class="flex space-x-6 items-center">
            <div id="status-indicator" class="flex items-center space-x-2 text-sm text-gray-400 opacity-0 transition-opacity duration-300">
                <div class="w-2 h-2 rounded-full bg-blue-500 animate-pulse"></div>
                <span id="status-text">Scanning...</span>
            </div>
            <button id="btn-scan" onclick="requestScan()" class="bg-blue-600/90 hover:bg-blue-500 text-white px-5 py-2 rounded-lg font-medium text-sm transition-all shadow-lg shadow-blue-900/50 flex items-center space-x-2">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                <span>Select Directory</span>
            </button>
        </div>
    </header>

    <!-- Main Workspace -->
    <main class="flex-1 flex overflow-hidden">
        
        <!-- Left: Interactive Sunburst Chart -->
        <div class="flex-1 relative flex flex-col items-center justify-center bg-gray-950 p-4">
            
            <!-- Breadcrumbs / Navigation -->
            <div class="absolute top-6 left-6 z-10 flex space-x-2 items-center bg-gray-900/80 p-2 px-4 rounded-full border border-gray-700 shadow-xl backdrop-blur-sm hidden" id="nav-overlay">
                <button onclick="goUp()" class="text-blue-400 hover:text-blue-300 flex items-center text-sm font-semibold pr-3 border-r border-gray-700 transition-colors">
                    <svg class="w-4 h-4 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 19l-7-7m0 0l7-7m-7 7h18"></path></svg>
                    Go Up
                </button>
                <div id="current-path" class="text-xs text-gray-400 font-mono tracking-tight pl-2 truncate max-w-lg"></div>
            </div>

            <!-- Welcome / Empty State -->
            <div id="empty-state" class="text-center text-gray-500 flex flex-col items-center space-y-4">
                <svg class="w-24 h-24 text-gray-800" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 002-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10"></path></svg>
                <h2 class="text-xl font-medium">No Drive Selected</h2>
                <p class="text-sm">Click 'Select Directory' to begin analyzing your storage.</p>
            </div>

            <!-- ECharts Container -->
            <div id="chart-container" class="w-full h-full opacity-0 transition-opacity duration-700" style="min-height: 400px;"></div>
        </div>

        <!-- Right: Details & Queue Sidebar (Glassmorphism) -->
        <div class="w-96 glass-panel flex flex-col shadow-2xl relative z-20">
            
            <!-- Details Panel (Top) -->
            <div class="flex-1 flex flex-col overflow-hidden">
                <div class="p-5 border-b border-gray-800 bg-gray-900/50">
                    <h2 id="details-title" class="text-lg font-bold text-gray-100 truncate">Contents</h2>
                    <p id="details-size" class="text-sm text-blue-400 font-semibold font-mono">0 B</p>
                </div>
                
                <!-- File List -->
                <div id="details-list" class="flex-1 overflow-y-auto p-2 space-y-1">
                    <!-- Dynamic content populated here -->
                </div>
            </div>

            <!-- Delete Queue (Bottom) -->
            <div class="h-[40%] flex flex-col border-t border-gray-800 bg-gray-900/80 shadow-[0_-10px_20px_rgba(0,0,0,0.2)]">
                <div class="p-4 border-b border-gray-800 flex justify-between items-center">
                    <h2 class="text-sm font-bold text-red-400 flex items-center uppercase tracking-wider">
                        <svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                        Queue (<span id="queue-count">0</span>)
                    </h2>
                    <span id="queue-size" class="text-xs font-mono text-gray-400">0 B</span>
                </div>
                
                <div id="queue-list" class="flex-1 overflow-y-auto p-2 space-y-1">
                    <!-- Queued items populated here -->
                </div>
                
                <div class="p-4 bg-gray-950/50 flex space-x-3">
                    <button id="btn-trash" onclick="executeDelete(false)" disabled class="flex-1 bg-gray-800 text-gray-400 hover:text-white hover:bg-orange-600 disabled:opacity-50 disabled:cursor-not-allowed py-2.5 rounded-lg text-sm font-semibold transition-colors border border-gray-700">
                        Send To Trash
                    </button>
                    <button id="btn-delete" onclick="executeDelete(true)" disabled class="flex-1 bg-red-900/60 text-red-300 hover:text-white hover:bg-red-600 disabled:opacity-50 disabled:cursor-not-allowed py-2.5 rounded-lg text-sm font-semibold transition-colors border border-red-900/50">
                        Delete
                    </button>
                </div>
            </div>
        </div>
    </main>

    <!-- Javascript Logic -->
    <script>
        let myChart = null;
        let isScanning = false;
        let pollInterval = null;
        
        let currentNodeId = null;
        let parentNodeId = null;
        
        let deleteQueue = new Map(); // id -> {name, size, path}

        function initChart() {
            const chartDom = document.getElementById('chart-container');
            myChart = echarts.init(chartDom, 'dark');
            window.addEventListener('resize', () => myChart.resize());
            myChart.on('click', function(params) {
                if (params.data && params.data.nodeId) {
                    loadNode(params.data.nodeId);
                }
            });
        }

        async function fetchAPI(endpoint, options = {}) {
            try {
                const res = await fetch(endpoint, options);
                if (!res.ok) return null;
                return await res.json();
            } catch (err) {
                console.error("API Error:", err);
                return null;
            }
        }

        function formatBytes(bytes) {
            if (!+bytes) return '0 B';
            const k = 1000;
            const sizes = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
            const i = Math.floor(Math.log(bytes) / Math.log(k));
            return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
        }

        async function requestScan() {
            document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');
            const res = await fetchAPI('/api/select_dir', { method: 'POST' });
            document.getElementById('btn-scan').classList.remove('opacity-50', 'cursor-wait');
            
            if (res && res.status === "scanning") {
                startPolling();
                document.getElementById('empty-state').classList.add('hidden');
                document.getElementById('chart-container').classList.remove('opacity-0');
                document.getElementById('nav-overlay').classList.remove('hidden');
            }
        }

        function startPolling() {
            if (pollInterval) clearInterval(pollInterval);
            
            const statusInd = document.getElementById('status-indicator');
            const statusText = document.getElementById('status-text');
            statusInd.classList.remove('opacity-0');
            
            pollInterval = setInterval(async () => {
                const status = await fetchAPI('/api/status');
                if (!status) return;
                
                statusText.innerText = `Scanned ${status.scanned_count} files...`;
                
                if (status.root_id && !currentNodeId) {
                    loadNode(status.root_id);
                } else if (currentNodeId) {
                    loadNode(currentNodeId, false);
                }

                if (!status.is_scanning) {
                    clearInterval(pollInterval);
                    statusInd.classList.add('opacity-0');
                    if (currentNodeId) loadNode(currentNodeId, false);
                }
            }, 1500);
        }

        function goUp() {
            if (parentNodeId) loadNode(parentNodeId);
        }

        async function loadNode(nodeId, animate = true) {
            const data = await fetchAPI(`/api/node?id=${nodeId}`);
            if (!data) return;

            currentNodeId = data.id;
            parentNodeId = data.parent_id;

            document.getElementById('details-title').innerText = data.name;
            document.getElementById('details-title').title = data.path;
            document.getElementById('details-size').innerText = formatBytes(data.size);
            document.getElementById('current-path').innerText = data.path;

            renderDetailsList(data.list_data);
            renderChart(data, animate);
        }

        function renderDetailsList(items) {
            const container = document.getElementById('details-list');
            container.innerHTML = '';
            
            if (items.length === 0) {
                container.innerHTML = '<div class="text-gray-500 text-sm text-center mt-4 italic">Empty Folder</div>';
                return;
            }

            items.forEach(item => {
                const el = document.createElement('div');
                el.className = 'list-item-anim flex justify-between items-center p-2 rounded hover:bg-gray-800 group cursor-pointer border border-transparent hover:border-gray-700';
                
                const icon = item.is_dir 
                    ? '<svg class="w-5 h-5 text-blue-400 mr-3 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20"><path d="M2 6a2 2 0 012-2h5l2 2h5a2 2 0 012 2v6a2 2 0 01-2 2H4a2 2 0 01-2-2V6z"></path></svg>'
                    : '<svg class="w-5 h-5 text-gray-400 mr-3 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>';
                
                el.innerHTML = `
                    <div class="flex items-center overflow-hidden flex-1 node-link">
                        ${icon}
                        <span class="text-sm text-gray-300 truncate group-hover:text-white transition-colors item-name"></span>
                    </div>
                    <div class="flex items-center pl-2 space-x-3">
                        <span class="text-xs font-mono text-gray-400 item-size"></span>
                        <button class="queue-btn text-gray-500 hover:text-red-400 p-1 rounded hover:bg-gray-700 transition-colors" title="Add to Delete Queue">
                            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"></path></svg>
                        </button>
                    </div>
                `;
                
                el.querySelector('.item-name').textContent = item.name;
                el.querySelector('.item-size').textContent = formatBytes(item.size);
                
                el.querySelector('.node-link').onclick = () => {
                    if (item.is_dir) loadNode(item.id);
                };
                
                el.querySelector('.queue-btn').onclick = (e) => {
                    e.stopPropagation();
                    addToQueue(item.id, item.name, item.size, item.path);
                };

                container.appendChild(el);
            });
        }

        function renderChart(data, animate) {
            const option = {
                backgroundColor: 'transparent',
                series: {
                    type: 'sunburst',
                    data: data.chart_data,
                    radius: ['20%', '90%'],
                    itemStyle: { borderRadius: 4, borderWidth: 2, borderColor: '#030712' },
                    label: {
                        show: true,
                        formatter: function (param) {
                            return param.treePathInfo.length > 1 && param.value > (data.size * 0.03) ? param.name : '';
                        },
                        color: '#ffffff',
                        textBorderColor: 'rgba(0,0,0,0.8)',
                        textBorderWidth: 2,
                        fontSize: 11
                    },
                    color: ['#3b82f6', '#8b5cf6', '#ec4899', '#f43f5e', '#f59e0b', '#10b981', '#06b6d4', '#6366f1'],
                    animationDurationUpdate: animate ? 700 : 0
                },
                tooltip: {
                    backgroundColor: 'rgba(17, 24, 39, 0.9)',
                    borderColor: '#374151',
                    textStyle: { color: '#e5e7eb' },
                    formatter: function (info) {
                        return `<div class="font-bold">${info.name}</div>
                                <div class="font-mono text-blue-400">${formatBytes(info.value)}</div>`;
                    }
                }
            };
            myChart.setOption(option);
        }

        function addToQueue(id, name, size, path) {
            if (!deleteQueue.has(id)) {
                deleteQueue.set(id, { name, size, path });
                renderQueue();
            }
        }
        
        function removeFromQueue(id) {
            deleteQueue.delete(id);
            renderQueue();
        }

        function renderQueue() {
            const container = document.getElementById('queue-list');
            container.innerHTML = '';
            
            let totalSize = 0;
            deleteQueue.forEach((item, id) => {
                totalSize += item.size;
                const el = document.createElement('div');
                el.className = 'flex justify-between items-center p-2 rounded bg-gray-950/50 border border-gray-800 hover:border-red-900/50 group';
                
                el.innerHTML = `
                    <div class="flex-1 min-w-0 pr-2 path-container">
                        <div class="text-sm text-gray-300 truncate item-name"></div>
                        <div class="text-xs font-mono text-gray-500 item-size"></div>
                    </div>
                    <button class="remove-btn text-gray-600 hover:text-red-400 p-1">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg>
                    </button>
                `;
                
                el.querySelector('.path-container').title = item.path;
                el.querySelector('.item-name').textContent = item.name;
                el.querySelector('.item-size').textContent = formatBytes(item.size);
                
                el.querySelector('.remove-btn').onclick = (e) => {
                    e.stopPropagation();
                    removeFromQueue(id);
                };
                
                container.appendChild(el);
            });

            document.getElementById('queue-count').innerText = deleteQueue.size;
            document.getElementById('queue-size').innerText = formatBytes(totalSize);

            const hasItems = deleteQueue.size > 0;
            document.getElementById('btn-trash').disabled = !hasItems;
            document.getElementById('btn-delete').disabled = !hasItems;
        }

        async function executeDelete(permanent) {
            if (deleteQueue.size === 0) return;
            
            const msg = permanent 
                ? `Permanently delete ${deleteQueue.size} items? This bypasses the recycle bin!`
                : `Move ${deleteQueue.size} items to the trash?`;
                
            if (!confirm(msg)) return;

            const ids = Array.from(deleteQueue.keys());
            const res = await fetchAPI('/api/delete', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ ids: ids, permanent: permanent })
            });

            if (res && res.success) {
                deleteQueue.clear();
                renderQueue();
                if (currentNodeId) loadNode(currentNodeId);
            } else {
                alert("An error occurred during deletion.");
            }
        }

        window.onload = initChart;
    </script>
</body>
</html>
"""

# ==========================================
# 2. BACKEND: SCANNER & DATA STRUCTURES
# ==========================================
class TreeNode:
    def __init__(self, path, is_dir, parent=None):
        self.path = path
        self.name = os.path.basename(path) or path  
        self.is_dir = is_dir
        self.parent = parent
        self._size = 0
        self.children = []
        self.access_denied = False
        self.lock = threading.Lock()

    @property
    def size(self):
        return self._size

    def add_size(self, amount):
        with self.lock:
            self._size += amount
        if self.parent:
            self.parent.add_size(amount)


class DiskScanner:
    def __init__(self):
        self.root_node = None
        self.is_scanning = False
        self.scanned_count = 0
        self.nodes_map = {} 
        self.lock = threading.Lock()

    def start_scan(self, start_path):
        with self.lock:
            self.nodes_map.clear()
            self.scanned_count = 0
            self.root_node = TreeNode(start_path, is_dir=True)
            self.nodes_map[str(id(self.root_node))] = self.root_node
            self.is_scanning = True

        threading.Thread(target=self._scan_worker, args=(start_path,), daemon=True).start()

    def _scan_worker(self, start_path):
        dirs_to_scan = queue.Queue()
        dirs_to_scan.put(self.root_node)
        seen_inodes = set()
        root_dev = None
        
        try:
            root_st = os.stat(start_path, follow_symlinks=False)
            seen_inodes.add((root_st.st_dev, root_st.st_ino))
            root_dev = root_st.st_dev
        except OSError:
            pass
        
        try:
            while not dirs_to_scan.empty():
                current_node = dirs_to_scan.get()
                try:
                    with os.scandir(current_node.path) as it:
                        for entry in it:
                            try:
                                if entry.is_symlink(): continue
                                if hasattr(entry, 'is_junction') and entry.is_junction(): continue
                                
                                st = entry.stat(follow_symlinks=False)
                                if root_dev is not None and st.st_dev != root_dev: continue
                                
                                file_id = (st.st_dev, st.st_ino)
                                if file_id in seen_inodes: continue
                                seen_inodes.add(file_id)
                                
                                is_dir = entry.is_dir(follow_symlinks=False)
                                is_file = entry.is_file(follow_symlinks=False)
                                if not is_dir and not is_file: continue
                                    
                                child = TreeNode(entry.path, is_dir, parent=current_node)
                                
                                with current_node.lock:
                                    current_node.children.append(child)
                                with self.lock:
                                    self.nodes_map[str(id(child))] = child
                                
                                if is_dir:
                                    dirs_to_scan.put(child)
                                else:
                                    actual_size = st.st_blocks * 512 if hasattr(st, 'st_blocks') else st.st_size
                                    child.add_size(actual_size)
                                    
                            except (PermissionError, OSError):
                                pass
                            
                            self.scanned_count += 1
                except (PermissionError, OSError):
                    current_node.access_denied = True
        finally:
            self.is_scanning = False

scanner = DiskScanner()

# ==========================================
# 3. OS NATIVE DIALOG INTEGRATION
# ==========================================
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

# ==========================================
# 4. BACKEND: LOCAL HTTP API SERVER
# ==========================================
def get_chart_data(node, current_depth=0, max_depth=2):
    if not node.is_dir or current_depth >= max_depth:
        return {"name": node.name, "value": node.size, "nodeId": str(id(node))}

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
        "children": children
    }

class WebAppAPIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_url = urlparse(self.path)
        
        # 1. Serve HTML
        if parsed_url.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            self.wfile.write(HTML_TEMPLATE.encode('utf-8'))
            return
            
        # 2. Serve Offline Assets (Tailwind & ECharts)
        elif parsed_url.path.startswith('/static/'):
            filename = os.path.basename(parsed_url.path)
            # Security: Only allow specific known frontend files
            if filename in ['tailwind.js', 'echarts.min.js']:
                filepath = get_asset_path(filename)
                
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

        elif parsed_url.path == '/favicon.ico':
            self.send_response(204)
            self.end_headers()
            return
            
        # 3. Polling Status API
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
            
        # 4. Drill-down Node Data API
        elif parsed_url.path == '/api/node':
            query = parse_qs(parsed_url.query)
            node_id = query.get('id', [None])[0]
            
            with scanner.lock:
                node = scanner.nodes_map.get(node_id)
                
            if not node:
                self.send_response(404)
                self.end_headers()
                return
                
            chart_data = get_chart_data(node, 0, 2).get('children', [])
            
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

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed_url = urlparse(self.path)
        
        if parsed_url.path == '/api/select_dir':
            directory = get_native_directory()
            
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

def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]

# ==========================================
# 5. STARTUP BOOTSTRAPPER
# ==========================================
if __name__ == "__main__":
    print("\n--- Disk Analyzer Pro (Airgapped / Offline Edition) ---")
    
    port = find_free_port()
    server = HTTPServer(('localhost', port), WebAppAPIHandler)
    
    print(f"Backend Server running securely on http://localhost:{port}")
    if not SEND2TRASH_AVAILABLE:
        print("Note: 'send2trash' not bundled. Deletions will bypass the recycle bin.")
        
    webbrowser.open(f"http://localhost:{port}")
    
    print("[BACKEND] Web Engine running. Close terminal to exit.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()