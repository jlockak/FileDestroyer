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
    myChart.on('mousedown', function (params) {
        if (params.data && params.data.nodeId) {
            chartDragData = params.data;
            startX = params.event.event.clientX;
            startY = params.event.event.clientY;
            isDragging = false;
        }
    });

    // 2. Chart Click (Only navigate if it wasn't a drag event)
    myChart.on('click', function (params) {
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
            } catch (err) {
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
        headers: { 'Content-Type': 'application/json' },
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

