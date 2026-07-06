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
import hashlib
import concurrent.futures
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# Safely attempt to load safe deletion library
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

# Safely attempt to load native webview wrapper
try:
    import webview
    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False

def get_asset_path(relative_path):
    """
    Get absolute path to resource, works for dev and for PyInstaller.
    When PyInstaller bundles the app, it extracts files to a temp folder _MEIPASS.
    """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    
    return os.path.join(base_path, relative_path)

# ==========================================
# 1. FRONTEND: HTML, CSS, JS TEMPLATE
# ==========================================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>File Destroyer</title>
    <!-- Offline Assets -->
    <script src="/static/js/tailwind.js"></script>
    <script src="/static/js/echarts.min.js"></script>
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
        ::-webkit-scrollbar { width: 8px; height: 8px; }
        ::-webkit-scrollbar-track { background: transparent; }
        ::-webkit-scrollbar-thumb { background: #4B5563; border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: #6B7280; }
        
        .glass-panel {
            background: rgba(31, 41, 55, 0.7);
            backdrop-filter: blur(10px);
            border-left: 1px solid rgba(255, 255, 255, 0.1);
        }
        
        .list-item-anim { transition: background-color 0.2s ease, transform 0.1s ease; }
        .list-item-anim:active { transform: scale(0.98); }
    </style>
</head>
<body class="bg-gray-950 text-gray-200 h-screen w-screen flex flex-col overflow-hidden font-sans select-none relative">

    <!-- Top Navigation Bar (Draggable in PyWebView) -->
    <header class="pywebview-drag-region cursor-move bg-gray-900 border-b border-gray-800 p-4 shadow-lg flex justify-between items-center z-10">
        <div class="flex items-center space-x-3">
            <img src="/static/images/icon.svg" class="w-8 h-8" alt="App Icon"/>
            <h1 class="text-xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-blue-400 to-purple-400 tracking-wide">File Destroyer</h1>
        </div>
        <div class="flex space-x-4 items-center">
            <div id="status-indicator" class="flex items-center space-x-2 text-sm text-gray-400 opacity-0 transition-opacity duration-300 mr-2">
                <div class="w-2 h-2 rounded-full bg-blue-500 animate-pulse"></div>
                <span id="status-text">Scanning...</span>
            </div>
            
            <button id="btn-dupes" onclick="openDupeModal()" disabled class="pywebview-no-drag bg-gray-800 hover:bg-gray-700 text-gray-300 disabled:opacity-50 disabled:cursor-not-allowed px-4 py-2 rounded-lg font-medium text-sm transition-all shadow-lg flex items-center space-x-2 border border-gray-700">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"></path></svg>
                <span>Find Duplicates</span>
            </button>

            <button id="btn-scan" onclick="requestScan()" class="pywebview-no-drag bg-blue-600/90 hover:bg-blue-500 text-white px-5 py-2 rounded-lg font-medium text-sm transition-all shadow-lg shadow-blue-900/50 flex items-center space-x-2">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"></path></svg>
                <span>Select Directory</span>
            </button>
        </div>
    </header>

    <!-- Main Workspace -->
    <main class="flex-1 flex overflow-hidden">
        <!-- Left: Interactive Sunburst Chart -->
        <div class="pywebview-no-drag flex-1 relative flex flex-col items-center justify-center bg-gray-950 p-4">
            
            <!-- Breadcrumbs / Navigation -->
            <div class="absolute top-6 left-6 z-10 flex space-x-2 items-center bg-gray-900/80 p-2 px-4 rounded-full border border-gray-700 shadow-xl backdrop-blur-sm hidden" id="nav-overlay">
                <button onclick="goUp()" class="text-blue-400 hover:text-blue-300 flex items-center text-sm font-semibold pr-3 border-r border-gray-700 transition-colors">
                    <svg class="w-4 h-4 mr-1" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 19l-7-7m0 0l7-7m-7 7h18"></path></svg>
                    Go Up
                </button>
                <div id="current-path" class="text-xs text-gray-400 font-mono tracking-tight pl-2 truncate max-w-lg"></div>
            </div>

            <!-- Welcome / Empty State -->
            <div id="empty-state" class="text-center text-gray-500 justify-center flex flex-col items-center space-y-4">
                <svg class="w-24 h-24 text-gray-800" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path>
                </svg>

                <h2 class="text-xl font-medium">No Folder Selected</h2>
                <p class="text-sm">Click 'Select Directory' to begin analyzing your storage.</p>
            </div>

            <!-- ECharts Container -->
            <div id="chart-container" class="w-full h-full opacity-0 transition-opacity duration-700" style="min-height: 400px;"></div>
        </div>

        <!-- Right: Details & Queue Sidebar -->
        <div class="pywebview-no-drag w-96 glass-panel flex flex-col shadow-2xl relative z-20">
            <!-- Details Panel (Top) -->
            <div class="flex-1 flex flex-col overflow-hidden">
                <div class="p-5 border-b border-gray-800 bg-gray-900/50">
                    <h2 id="details-title" class="text-lg font-bold text-gray-100 truncate">Contents</h2>
                    <p id="details-size" class="text-sm text-blue-400 font-semibold font-mono">0 B</p>
                </div>
                <div id="details-list" class="flex-1 overflow-y-auto p-2 space-y-1"></div>
            </div>

            <!-- Delete Queue (Bottom) - Now an ID for Drag & Drop -->
            <div id="queue-container" class="h-[40%] flex flex-col border-t-2 border-gray-800 bg-gray-900/80 shadow-[0_-10px_20px_rgba(0,0,0,0.2)] transition-colors duration-200">
                <div class="p-4 border-b border-gray-800 flex justify-between items-center pointer-events-none">
                    <h2 class="text-sm font-bold text-red-400 flex items-center uppercase tracking-wider">
                        <svg class="w-4 h-4 mr-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg>
                        Queue (<span id="queue-count">0</span>)
                    </h2>
                    <span id="queue-size" class="text-xs font-mono text-gray-400">0 B</span>
                </div>
                <div id="queue-list" class="flex-1 overflow-y-auto p-2 space-y-1"></div>
                
                <div class="p-4 bg-gray-950/50 flex space-x-3">
                    <button id="btn-trash" onclick="executeDelete(false)" disabled class="flex-1 bg-gray-800 text-gray-400 hover:text-white hover:bg-orange-600 disabled:opacity-50 disabled:cursor-not-allowed py-2.5 rounded-lg text-sm font-semibold transition-colors border border-gray-700">Send To Trash</button>
                    <button id="btn-delete" onclick="executeDelete(true)" disabled class="flex-1 bg-red-900/60 text-red-300 hover:text-white hover:bg-red-600 disabled:opacity-50 disabled:cursor-not-allowed py-2.5 rounded-lg text-sm font-semibold transition-colors border border-red-900/50">Delete</button>
                </div>
            </div>
        </div>
    </main>

    <!-- Duplicate Finder Modal -->
    <div id="dupe-modal" class="fixed inset-0 bg-black/80 z-50 hidden flex justify-center items-center backdrop-blur-sm">
        <div class="bg-gray-900 border border-gray-700 w-11/12 max-w-5xl h-[85vh] rounded-xl shadow-2xl flex flex-col">
            <div class="p-5 border-b border-gray-800 flex justify-between items-center bg-gray-850 rounded-t-xl">
                <div>
                    <h2 class="text-xl font-bold text-white flex items-center">
                        <svg class="w-6 h-6 mr-2 text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"></path></svg>
                        Duplicate Files
                    </h2>
                    <p class="text-sm text-gray-400 mt-1">Found based on exact cryptographic hash matches.</p>
                </div>
                <button onclick="closeDupeModal()" class="text-gray-400 hover:text-white bg-gray-800 hover:bg-gray-700 rounded-lg p-2 transition">
                    <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg>
                </button>
            </div>
            <div class="p-6 flex-1 overflow-y-auto" id="dupe-content">
                <!-- Content injected via JS -->
            </div>
        </div>
    </div>

    <!-- Javascript Logic -->
    <script>
        let myChart = null;
        let isScanning = false;
        let pollInterval = null;
        let dupePollInterval = null;
        
        let currentNodeId = null;
        let parentNodeId = null;
        let deleteQueue = new Map();

        // Custom variables for ECharts Drag & Drop integration
        let chartDragData = null;
        let dragGhost = null;
        let startX = 0, startY = 0;
        let isDragging = false;

        function initChart() {
            const chartDom = document.getElementById('chart-container');
            myChart = echarts.init(chartDom, 'dark');
            window.addEventListener('resize', () => myChart.resize());
            
            // 1. Chart Mousedown (Detect potential drag start)
            myChart.on('mousedown', function(params) {
                if (params.data && params.data.nodeId) {
                    chartDragData = params.data;
                    startX = params.event.event.clientX;
                    startY = params.event.event.clientY;
                    isDragging = false;
                }
            });

            // 2. Chart Click (Only navigate if it wasn't a drag event)
            myChart.on('click', function(params) {
                if (isDragging) return; // Cancel click event if we dragged it!
                if (params.data && params.data.nodeId) {
                    loadNode(params.data.nodeId);
                }
            });

            // 3. Global Mouse Move (Handle floating drag ghost)
            window.addEventListener('mousemove', (e) => {
                if (chartDragData && e.buttons === 1) { // Left mouse button held
                    if (e.cancelable) e.preventDefault(); // Safely stop native drag / text selection
                    
                    const dist = Math.hypot(e.clientX - startX, e.clientY - startY);
                    if (dist > 5) {
                        isDragging = true;
                        
                        // Create the floating label if it doesn't exist
                        if (!dragGhost) {
                            dragGhost = document.createElement('div');
                            dragGhost.className = 'fixed pointer-events-none z-[100] bg-red-900/90 text-white px-3 py-2 rounded shadow-2xl text-sm font-bold flex items-center space-x-2 border border-red-500';
                            dragGhost.innerHTML = `<svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"></path></svg><span>Queue: ${chartDragData.name}</span>`;
                            document.body.appendChild(dragGhost);
                        }
                        
                        // Follow the cursor
                        dragGhost.style.left = (e.clientX + 15) + 'px';
                        dragGhost.style.top = (e.clientY + 15) + 'px';

                        // Check if hovering over the Queue Target container
                        const qc = document.getElementById('queue-container');
                        const rect = qc.getBoundingClientRect();
                        if (e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom) {
                            qc.classList.add('bg-gray-800', 'border-red-500/70');
                        } else {
                            qc.classList.remove('bg-gray-800', 'border-red-500/70');
                        }
                    }
                } else {
                    cleanupCustomDrag();
                }
            }, { passive: false }); // Ensure we are allowed to preventDefault

            // 4. Global Mouse Up (Trigger Drop)
            window.addEventListener('mouseup', (e) => {
                if (isDragging && chartDragData && dragGhost) {
                    const qc = document.getElementById('queue-container');
                    const rect = qc.getBoundingClientRect();
                    // If dropped directly into the queue box
                    if (e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom) {
                        addToQueue(chartDragData.nodeId, chartDragData.name, chartDragData.value, chartDragData.path || chartDragData.name);
                    }
                }
                cleanupCustomDrag();
                // Delay resetting drag state slightly so the ECharts click event fires cleanly
                setTimeout(() => { isDragging = false; }, 50);
            });
        }
        
        function cleanupCustomDrag() {
            if (dragGhost) {
                dragGhost.remove();
                dragGhost = null;
            }
            chartDragData = null;
            const qc = document.getElementById('queue-container');
            if (qc) qc.classList.remove('bg-gray-800', 'border-red-500/70');
        }

        // HTML5 Drag and Drop for the Details List
        function initDragAndDrop() {
            const qc = document.getElementById('queue-container');

            qc.ondragover = (e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'copy';
                qc.classList.add('bg-gray-800', 'border-red-500/70');
            };

            qc.ondragleave = (e) => {
                qc.classList.remove('bg-gray-800', 'border-red-500/70');
            };

            qc.ondrop = (e) => {
                e.preventDefault();
                qc.classList.remove('bg-gray-800', 'border-red-500/70');
                const dataStr = e.dataTransfer.getData('application/json');
                if (dataStr) {
                    try {
                        const item = JSON.parse(dataStr);
                        addToQueue(item.id, item.name, item.size, item.path);
                    } catch(err) {
                        console.error("Drop Error:", err);
                    }
                }
            };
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

        // ====== SCANNING LOGIC ======
        async function requestScan() {
            document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');
            const res = await fetchAPI('/api/select_dir', { method: 'POST' });
            document.getElementById('btn-scan').classList.remove('opacity-50', 'cursor-wait');
            
            if (res && res.status === "scanning") {
                startPolling();
                document.getElementById('empty-state').classList.add('hidden');
                document.getElementById('chart-container').classList.remove('opacity-0');
                document.getElementById('nav-overlay').classList.remove('hidden');
                
                // Disable dupes button while scanning
                document.getElementById('btn-dupes').disabled = true;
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
                    
                    // Enable duplicate finder once scan completes
                    if (status.root_id) {
                        document.getElementById('btn-dupes').disabled = false;
                    }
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
                // Added cursor-pointer to indicate it's draggable
                el.className = 'list-item-anim flex justify-between items-center p-2 rounded hover:bg-gray-800 group cursor-pointer border border-transparent hover:border-gray-700';
                
                // Set HTML5 Drag properties
                el.draggable = true;
                el.title = "Drag item to queue or click to navigate";
                el.ondragstart = (e) => {
                    e.dataTransfer.setData('application/json', JSON.stringify({
                        id: item.id,
                        name: item.name,
                        size: item.size,
                        path: item.path
                    }));
                    e.dataTransfer.effectAllowed = 'copy';
                };
                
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
                el.querySelector('.node-link').onclick = () => { if (item.is_dir) loadNode(item.id); };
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
                                <div class="font-mono text-blue-400">${formatBytes(info.value)}</div>
                                <div class="text-xs text-gray-400 mt-1 italic">Click to open, Drag to Queue</div>`;
                    }
                }
            };
            myChart.setOption(option);
        }

        // ====== DUPLICATE FINDER LOGIC ======
        async function openDupeModal() {
            document.getElementById('dupe-modal').classList.remove('hidden');
            const content = document.getElementById('dupe-content');
            content.innerHTML = '<div class="text-center mt-20 text-gray-400 text-lg">Initializing Algorithm...</div>';
            
            await fetchAPI('/api/dupes/start', { method: 'POST' });
            
            if (dupePollInterval) clearInterval(dupePollInterval);
            dupePollInterval = setInterval(async () => {
                const status = await fetchAPI('/api/dupes/status');
                if (!status) return;
                
                if (status.is_running) {
                    let pct = status.total > 0 ? Math.round((status.progress / status.total) * 100) : 0;
                    content.innerHTML = `
                        <div class="flex flex-col items-center justify-center h-full space-y-6 mt-10">
                            <div class="w-16 h-16 border-4 border-blue-500 border-t-transparent rounded-full animate-spin"></div>
                            <div class="text-xl font-medium text-white">Cryptographically verifying files...</div>
                            <div class="text-md text-gray-400 font-mono">${status.progress} / ${status.total} files analyzed</div>
                            <div class="w-full max-w-md bg-gray-800 rounded-full h-3 mt-4 border border-gray-700 overflow-hidden">
                              <div class="bg-gradient-to-r from-blue-600 to-purple-500 h-3 rounded-full transition-all duration-300" style="width: ${pct}%"></div>
                            </div>
                        </div>
                    `;
                } else {
                    clearInterval(dupePollInterval);
                    renderDupeResults(status.results);
                }
            }, 1000);
        }

        function closeDupeModal() {
            document.getElementById('dupe-modal').classList.add('hidden');
            if (dupePollInterval) clearInterval(dupePollInterval);
        }

        function renderDupeResults(results) {
            const container = document.getElementById('dupe-content');
            container.innerHTML = '';
            
            if (results.length === 0) {
                container.innerHTML = `
                    <div class="flex flex-col items-center justify-center h-full text-gray-500 mt-20">
                        <svg class="w-24 h-24 mb-4 opacity-50" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                        <h3 class="text-2xl font-bold text-gray-300">No duplicates found!</h3>
                        <p class="mt-2">Your drive is remarkably clean.</p>
                    </div>`;
                return;
            }

            let totalWasted = 0;
            results.forEach(group => {
                totalWasted += group.size * (group.files.length - 1);
            });

            const statsHeader = document.createElement('div');
            statsHeader.className = 'mb-6 flex justify-between items-center bg-blue-900/20 p-4 rounded-lg border border-blue-900/50 shadow-inner';
            statsHeader.innerHTML = `
                <div>
                    <h3 class="text-lg font-bold text-blue-100">Found ${results.length} Identical Groups</h3>
                    <p class="text-sm text-blue-300/80">You can safely remove the redundancies to reclaim space.</p>
                </div>
                <div class="text-right">
                    <div class="text-sm text-gray-400">Potential Savings</div>
                    <div class="text-2xl font-black text-green-400 font-mono">${formatBytes(totalWasted)}</div>
                </div>
            `;
            container.appendChild(statsHeader);

            results.forEach((group, index) => {
                const groupEl = document.createElement('div');
                groupEl.className = 'mb-6 bg-gray-900/80 border border-gray-700/50 rounded-lg overflow-hidden shadow-lg';
                
                const header = document.createElement('div');
                header.className = 'bg-gray-800/80 p-3 flex justify-between items-center border-b border-gray-700/50';
                header.innerHTML = `
                    <div class="flex items-center">
                        <span class="font-bold text-gray-200 bg-gray-700 px-2 py-0.5 rounded text-xs mr-3">GROUP ${index + 1}</span>
                        <span class="text-blue-400 font-mono text-sm font-semibold">${formatBytes(group.size)} each</span>
                    </div>
                    <button class="queue-all-btn text-xs bg-gray-700 hover:bg-red-900/80 text-white hover:text-red-200 border border-gray-600 hover:border-red-800 px-3 py-1.5 rounded transition shadow-sm font-medium">
                        Queue All but One
                    </button>
                `;
                
                // Add secure click handler for the batch button
                header.querySelector('.queue-all-btn').onclick = () => {
                    for (let i = 1; i < group.files.length; i++) {
                        const file = group.files[i];
                        addToQueue(file.id, file.name, file.size, file.path);
                    }
                    closeDupeModal(); // Auto-close to show them in the right pane
                };
                groupEl.appendChild(header);

                const list = document.createElement('div');
                list.className = 'divide-y divide-gray-800/50';
                
                group.files.forEach((file) => {
                    const row = document.createElement('div');
                    row.className = 'p-3 flex justify-between items-center hover:bg-gray-800 transition group/row';
                    
                    row.innerHTML = `
                        <div class="flex items-center overflow-hidden pr-4">
                            <svg class="w-4 h-4 text-gray-500 mr-3 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>
                            <div class="text-sm text-gray-300 truncate font-mono path-text select-all"></div>
                        </div>
                        <button class="queue-single-btn opacity-0 group-hover/row:opacity-100 text-xs bg-red-900/50 hover:bg-red-700 text-red-200 px-3 py-1 rounded transition border border-red-900/50">
                            Queue
                        </button>
                    `;
                    
                    // Secure assignments
                    row.querySelector('.path-text').textContent = file.path;
                    row.querySelector('.path-text').title = file.path;
                    row.querySelector('.queue-single-btn').onclick = () => {
                        addToQueue(file.id, file.name, file.size, file.path);
                    };
                    
                    list.appendChild(row);
                });
                
                groupEl.appendChild(list);
                container.appendChild(groupEl);
            });
        }

        // ====== DELETE QUEUE LOGIC ======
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
                el.querySelector('.remove-btn').onclick = (e) => { e.stopPropagation(); removeFromQueue(id); };
                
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

        window.onload = () => {
            initChart();
            initDragAndDrop();
        };
    </script>
</body>
</html>
"""

# ==========================================
# 2. BACKEND: DATA STRUCTURES & SCANNERS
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


class DuplicateFinder:
    """Async engine to find exact duplicate files via a high-performance two-pass hashing algorithm."""
    def __init__(self, scanner):
        self.scanner = scanner
        self.is_running = False
        self.progress = 0
        self.total = 0
        self.results = []
    
    def start(self):
        if self.is_running: return
        self.is_running = True
        self.results = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            # 1. Gather all files mapped by exact byte size
            files_by_size = {}
            with self.scanner.lock:
                for node in self.scanner.nodes_map.values():
                    if not node.is_dir and not node.access_denied and node.size > 0:
                        files_by_size.setdefault(node.size, []).append(node)
            
            # Filter out unique sizes immediately (Fastest elimination)
            candidates = [nodes for nodes in files_by_size.values() if len(nodes) > 1]
            self.total = sum(len(nodes) for nodes in candidates)
            self.progress = 0
            
            # Helper to process hashing in parallel threads
            def process_hashes(node_list, fast_mode):
                hash_groups = {}
                # ThreadPoolExecutor is excellent here since file hashing is highly I/O bound
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future_to_node = {}
                    for nodes in node_list:
                        for node in nodes:
                            if not self.is_running: return hash_groups
                            if not os.path.exists(node.path): continue
                            future = executor.submit(self._get_hash, node.path, fast=fast_mode)
                            future_to_node[future] = node
                    
                    for future in concurrent.futures.as_completed(future_to_node):
                        if not self.is_running: return hash_groups
                        node = future_to_node[future]
                        try:
                            fh = future.result()
                            if fh:
                                hash_groups.setdefault(fh, []).append(node)
                        except Exception:
                            pass
                        
                        self.progress += 0.2 if fast_mode else 1
                return hash_groups

            # 2. First Pass: Hash only the first 4KB in parallel
            fast_hash_groups = process_hashes(candidates, fast_mode=True)
            if not self.is_running: return
            
            deep_candidates = [nodes for nodes in fast_hash_groups.values() if len(nodes) > 1]
            
            # Recalculate remaining workload for deep hashing
            self.progress = 0
            self.total = sum(len(nodes) for nodes in deep_candidates)
            
            # 3. Second Pass: Full cryptographic hash in parallel for survivors
            full_hash_groups = process_hashes(deep_candidates, fast_mode=False)
            if not self.is_running: return
            
            # 4. Finalize Results
            for file_hash, nodes in full_hash_groups.items():
                if len(nodes) > 1:
                    self.results.append({
                        'hash': file_hash,
                        'size': nodes[0].size,
                        'files': [{'id': str(id(n)), 'path': n.path, 'name': n.name, 'size': n.size} for n in nodes]
                    })
            
            self.results.sort(key=lambda x: x['size'], reverse=True)
        except Exception as e:
            print(f"[BACKEND: DUPES] Error: {e}")
        finally:
            self.is_running = False

    def _get_hash(self, path, fast=False):
        hasher = hashlib.sha256()
        try:
            with open(path, 'rb') as f:
                if fast:
                    hasher.update(f.read(4096))
                else:
                    while chunk := f.read(65536):
                        hasher.update(chunk)
            return hasher.hexdigest()
        except Exception:
            return None


scanner = DiskScanner()
dupe_finder = DuplicateFinder(scanner)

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

class WebAppAPIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_url = urlparse(self.path)
        
        if parsed_url.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            self.wfile.write(HTML_TEMPLATE.encode('utf-8'))
            return
            
        # Updated to serve files specifically out of the /static/js/ sub-directory
        elif parsed_url.path.startswith('/static/js/'):
            filename = os.path.basename(parsed_url.path)
            if filename in ['tailwind.js', 'echarts.min.js']:
                
                # Reconstruct the proper path with the new sub-directory
                filepath = get_asset_path(os.path.join('static', 'js', filename))
                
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
            filepath = get_asset_path(os.path.join('static', 'images', filename))
            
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

        elif parsed_url.path == '/favicon.ico':
            self.send_response(204)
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

def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]

# ==========================================
# 5. STARTUP BOOTSTRAPPER
# ==========================================
if __name__ == "__main__":
    print("\n--- File Destroyer (Airgapped / Offline Edition) ---")
    
    port = find_free_port()
    server = HTTPServer(('localhost', port), WebAppAPIHandler)
    
    # Run the server in a background thread so the main thread can host the UI
    threading.Thread(target=server.serve_forever, daemon=True).start()
    
    print(f"Backend Server running securely on http://localhost:{port}")
    if not SEND2TRASH_AVAILABLE:
        print("Note: 'send2trash' not bundled. Deletions will bypass the recycle bin.")
        
    app_url = f"http://localhost:{port}"
    
    if PYWEBVIEW_AVAILABLE:
        print("[BACKEND] Launching native window via PyWebView...")
        
        # Look for the .png version of the icon for the window title bar/taskbar
        icon_path = get_asset_path(os.path.join('static', 'images', 'icon.ico'))
        
        # Creates a standalone native window using the OS's built-in web engine
        webview.create_window(
            'File Destroyer', 
            app_url, 
            width=1280, 
            height=800, 
            background_color='#030712',
            frameless=True,
            easy_drag=False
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
    server.server_close()