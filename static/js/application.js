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

// Build the Premium "Dracula" palette dynamically from Tailwind Config
const dColors = tailwind.config.theme.extend.colors.dracula;
const CHART_COLORS = [
    dColors.pink,
    dColors.purple,
    dColors.cyan,
    dColors.green,
    dColors.yellow,
    dColors.orange,
    dColors.red,
    dColors.blue
];

function initChart() {
    const chartDom = document.getElementById('chart-container');
    const isDark = document.documentElement.classList.contains('dark');
    myChart = echarts.init(chartDom, isDark ? 'dark' : 'light');
    window.addEventListener('resize', () => myChart.resize());

    // 1. Chart Mousedown
    myChart.on('mousedown', function (params) {
        if (params.data && params.data.nodeId) {
            chartDragData = params.data;
            startX = params.event.event.clientX;
            startY = params.event.event.clientY;
            isDragging = false;
        }
    });

    // 2. Chart Click
    myChart.on('click', function (params) {
        if (isDragging) return;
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
// ====== SCANNING LOGIC ======
async function requestScan(directPath = null) {
    document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');

    // If a direct path is passed (from clicking a drive card), send it in the body.
    // Otherwise (from clicking the Select Directory button), send a blank request.
    const options = directPath
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: directPath }) }
        : { method: 'POST' };

    const res = await fetchAPI('/api/select_dir', options);
    document.getElementById('btn-scan').classList.remove('opacity-50', 'cursor-wait');

    if (res && res.status === "scanning") {
        startPolling();
        document.getElementById('empty-state').classList.add('hidden');

        // Remove both opacity and pointer-events-none so the chart is clickable
        document.getElementById('chart-container').classList.remove('opacity-0', 'pointer-events-none');

        document.getElementById('nav-overlay').classList.remove('hidden');

        // Disable dupes button while scanning
        document.getElementById('btn-dupes').disabled = true;
    }
}

async function cancelScan() {
    document.getElementById('btn-cancel').classList.add('opacity-50', 'cursor-wait');
    document.getElementById('status-text').innerText = "Cancelling...";
    await fetchAPI('/api/cancel_scan', { method: 'POST' });
}

function startPolling() {
    if (pollInterval) clearInterval(pollInterval);

    const statusInd = document.getElementById('status-indicator');
    const statusText = document.getElementById('status-text');
    statusInd.classList.remove('opacity-0');

    // --- SWAP BUTTONS ON START ---
    document.getElementById('btn-scan').classList.add('hidden');
    document.getElementById('btn-cancel').classList.remove('hidden', 'opacity-50', 'cursor-wait');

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

            if (status.root_id) {
                document.getElementById('btn-dupes').disabled = false;
            }

            // --- SWAP BUTTONS BACK ON FINISH/CANCEL ---
            document.getElementById('btn-scan').classList.remove('hidden');
            document.getElementById('btn-cancel').classList.add('hidden');
        }
    }, 1500);
}

function goUp() {
    if (parentNodeId) loadNode(parentNodeId);
}

async function returnToHome() {
    // 1. Cancel any active scans gracefully in the background
    const status = await fetchAPI('/api/status');
    if (status && status.is_scanning) {
        cancelScan();
    }

    // 2. Hide chart and navigation overlay
    document.getElementById('chart-container').classList.add('opacity-0', 'pointer-events-none');
    document.getElementById('nav-overlay').classList.add('hidden');

    // 3. Clear ECharts to free memory and avoid ghost data flashes
    if (myChart) myChart.clear();

    // 4. Clear the details panel
    document.getElementById('details-title').innerText = "Contents";
    document.getElementById('details-size').innerText = "0 B";
    document.getElementById('details-list').innerHTML = '';
    document.getElementById('current-path').innerText = '';

    // 5. Reset JS state variables
    currentNodeId = null;
    parentNodeId = null;
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
    
    // Reset top navbar UI
    document.getElementById('status-indicator').classList.add('opacity-0');
    document.getElementById('btn-cancel').classList.add('hidden');
    document.getElementById('btn-scan').classList.remove('hidden');

    // 6. Show the dashboard and refresh the drive data
    document.getElementById('empty-state').classList.remove('hidden');

    document.getElementById('chart-center-text').classList.add('opacity-0');

    loadDrives();
}

async function loadNode(nodeId, animate = true) {
    const data = await fetchAPI(`/api/node?id=${nodeId}`);
    if (!data) return;

    currentNodeId = data.id;
    parentNodeId = data.parent_id;

    // Existing sidebar data...
    document.getElementById('details-title').innerText = data.name;
    document.getElementById('details-title').title = data.path;
    document.getElementById('details-size').innerText = formatBytes(data.size);
    document.getElementById('current-path').innerText = data.path;

    // --- NEW: Inject data into Donut Hole ---
    document.getElementById('center-title').innerText = data.name;
    document.getElementById('center-size').innerText = formatBytes(data.size);
    document.getElementById('chart-center-text').classList.remove('opacity-0');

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

    items.forEach((item, index) => {
        const el = document.createElement('div');

        // --- NEW: Zebra Striping ---
        const zebraClass = index % 2 === 0 ? 'bg-transparent' : 'bg-gray-100/50 dark:bg-gray-800/30';

        el.className = `list-item-anim flex justify-between items-center p-2 rounded-lg hover:bg-gray-200 dark:hover:bg-gray-700 group cursor-pointer border border-transparent transition-colors ${zebraClass}`;

        el.draggable = true;
        el.title = "Drag item to queue or click to navigate";
        el.ondragstart = (e) => {
            e.dataTransfer.setData('application/json', JSON.stringify({ id: item.id, name: item.name, size: item.size, path: item.path }));
            e.dataTransfer.effectAllowed = 'copy';
        };

        // --- NEW: Color Swatch (Matches the ECharts algorithm perfectly) ---
        const color = CHART_COLORS[index % CHART_COLORS.length];
        const swatch = `<div class="w-3 h-3 rounded-full mr-3 flex-shrink-0 shadow-sm" style="background-color: ${color}"></div>`;

        const icon = item.is_dir
            ? '<svg class="w-5 h-5 text-blue-500 dark:text-blue-400 mr-2 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20"><path d="M2 6a2 2 0 012-2h5l2 2h5a2 2 0 012 2v6a2 2 0 01-2 2H4a2 2 0 01-2-2V6z"></path></svg>'
            : '<svg class="w-5 h-5 text-gray-400 mr-2 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>';

        // --- NEW: Better Typography (font-medium added) ---
        el.innerHTML = `
            <div class="flex items-center overflow-hidden flex-1 node-link">
                ${swatch}
                ${icon}
                <span class="text-sm text-gray-800 dark:text-gray-300 font-medium truncate group-hover:text-black dark:group-hover:text-white transition-colors item-name"></span>
            </div>
            <div class="flex items-center pl-2 space-x-1">
                <span class="text-xs font-mono text-gray-500 dark:text-gray-400 item-size mr-2"></span>
                <button class="reveal-btn text-gray-400 dark:text-gray-500 hover:text-blue-500 dark:hover:text-blue-400 p-1 rounded hover:bg-gray-200 dark:hover:bg-gray-700 transition-colors" title="Reveal in OS">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path></svg>
                </button>
                <button class="queue-btn text-gray-400 dark:text-gray-500 hover:text-red-500 dark:hover:text-red-400 p-1 rounded hover:bg-gray-200 dark:hover:bg-gray-700 transition-colors" title="Add to Delete Queue">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"></path></svg>
                </button>
            </div>
        `;

        el.querySelector('.item-name').textContent = item.name;
        el.querySelector('.item-size').textContent = formatBytes(item.size);
        el.querySelector('.node-link').onclick = () => { if (item.is_dir) loadNode(item.id); };
        el.querySelector('.reveal-btn').onclick = (e) => { e.stopPropagation(); revealInOS(item.path); };
        el.querySelector('.queue-btn').onclick = (e) => { e.stopPropagation(); addToQueue(item.id, item.name, item.size, item.path); };

        container.appendChild(el);
    });
}

function renderQueue() {
    const container = document.getElementById('queue-list');
    container.innerHTML = '';

    let totalSize = 0;
    deleteQueue.forEach((item, id) => {
        totalSize += item.size;
        const el = document.createElement('div');
        // UPDATE: Light mode borders and backgrounds
        el.className = 'flex justify-between items-center p-2 rounded bg-white dark:bg-gray-950/50 border border-gray-200 dark:border-gray-800 hover:border-red-300 dark:hover:border-red-900/50 group shadow-sm dark:shadow-none';

        el.innerHTML = `
            <div class="flex-1 min-w-0 pr-2 path-container">
                <div class="text-sm text-gray-800 dark:text-gray-300 truncate item-name"></div>
                <div class="text-xs font-mono text-gray-500 dark:text-gray-500 item-size"></div>
            </div>
            <div class="flex items-center space-x-1">
                <button class="reveal-btn text-gray-400 dark:text-gray-600 hover:text-blue-500 dark:hover:text-blue-400 p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="Reveal in OS">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path></svg>
                </button>
                <button class="remove-btn text-gray-400 dark:text-gray-600 hover:text-red-500 dark:hover:text-red-400 p-1 rounded hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors" title="Remove from Queue">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg>
                </button>
            </div>
        `;

        el.querySelector('.path-container').title = item.path;
        el.querySelector('.item-name').textContent = item.name;
        el.querySelector('.item-size').textContent = formatBytes(item.size);

        el.querySelector('.reveal-btn').onclick = (e) => { e.stopPropagation(); revealInOS(item.path); };
        el.querySelector('.remove-btn').onclick = (e) => { e.stopPropagation(); removeFromQueue(id); };

        container.appendChild(el);
    });

    document.getElementById('queue-count').innerText = deleteQueue.size;
    document.getElementById('queue-size').innerText = formatBytes(totalSize);

    const hasItems = deleteQueue.size > 0;
    document.getElementById('btn-trash').disabled = !hasItems;
    document.getElementById('btn-delete').disabled = !hasItems;
}

function renderChart(data, animate) {
    const isDark = document.documentElement.classList.contains('dark');
    // Match the border exactly to the base.html background colors
    const borderColor = isDark ? '#030712' : '#f9fafb';

    const option = {
        backgroundColor: 'transparent',
        color: CHART_COLORS,
        series: {
            type: 'sunburst',
            data: data.chart_data,
            radius: ['35%', '90%'], // Increased inner radius for the Donut Hole text
            itemStyle: { borderRadius: 4, borderWidth: 2, borderColor: borderColor },
            label: { show: false },
            animationDurationUpdate: animate ? 700 : 0
        },
        tooltip: {
            backgroundColor: isDark ? 'rgba(17, 24, 39, 0.9)' : 'rgba(255, 255, 255, 0.9)',
            borderColor: isDark ? '#374151' : '#e5e7eb',
            textStyle: { color: isDark ? '#e5e7eb' : '#111827' },
            formatter: function (info) {
                return `<div class="font-bold">${info.name}</div>
                        <div class="font-mono text-blue-500">${formatBytes(info.value)}</div>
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
                    <p class="text-sm text-blue-300/80 mb-3">You can safely remove the redundancies to reclaim space.</p>
                    <button id="master-queue-all-btn" class="bg-red-600 hover:bg-red-500 text-white font-bold py-2 px-4 rounded transition shadow text-sm">
                        Auto-Queue All Redundancies
                    </button>
                </div>
                <div class="text-right">
                    <div class="text-sm text-gray-400">Potential Savings</div>
                    <div class="text-2xl font-black text-green-400 font-mono">${formatBytes(totalWasted)}</div>
                </div>
            `;
    container.appendChild(statsHeader);

    // Master Queue All action
    statsHeader.querySelector('#master-queue-all-btn').onclick = () => {
        results.forEach(g => {
            for (let i = 1; i < g.files.length; i++) {
                addToQueue(g.files[i].id, g.files[i].name, g.files[i].size, g.files[i].path);
            }
        });
        const st = container.scrollTop;
        renderDupeResults(results);
        container.scrollTop = st;
    };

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

        header.querySelector('.queue-all-btn').onclick = () => {
            for (let i = 1; i < group.files.length; i++) {
                const file = group.files[i];
                addToQueue(file.id, file.name, file.size, file.path);
            }
            // Removed closeDupeModal();
            const st = container.scrollTop;
            renderDupeResults(results);
            container.scrollTop = st;
        };
        groupEl.appendChild(header);

        const list = document.createElement('div');
        list.className = 'divide-y divide-gray-800/50';

        group.files.forEach((file, fileIndex) => {
            const isKept = (fileIndex === 0);
            const isQueued = deleteQueue.has(file.id);

            const row = document.createElement('div');
            row.className = `p-3 flex justify-between items-center transition group/row ${isQueued ? 'bg-gray-800/40 opacity-50' : (isKept ? 'bg-green-900/10' : 'hover:bg-gray-800')}`;

            let actionsHtml = '';
            if (isKept) {
                actionsHtml = `<span class="text-xs bg-green-900/50 text-green-400 border border-green-800 px-2 py-1 rounded font-bold">KEPT</span>`;
            } else if (isQueued) {
                actionsHtml = `
                    <button class="queue-single-btn text-xs bg-gray-700 hover:bg-gray-600 text-white px-3 py-1 rounded transition border border-gray-600 mr-2">Unqueue</button>
                    <span class="text-xs bg-red-900/50 text-red-400 border border-red-800 px-2 py-1 rounded font-bold">QUEUED</span>
                `;
            } else {
                actionsHtml = `
                    <button class="keep-this-btn opacity-0 group-hover/row:opacity-100 text-xs bg-blue-900/50 hover:bg-blue-700 text-blue-200 px-3 py-1 rounded transition border border-blue-900/50 mr-2">Keep This</button>
                    <button class="queue-single-btn opacity-0 group-hover/row:opacity-100 text-xs bg-red-900/50 hover:bg-red-700 text-red-200 px-3 py-1 rounded transition border border-red-900/50">Queue</button>
                `;
            }

            row.innerHTML = `
                        <div class="flex items-center overflow-hidden pr-4">
                            <svg class="w-4 h-4 ${isKept ? 'text-green-500' : 'text-gray-500'} mr-3 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>
                            <div class="text-sm ${isKept ? 'text-green-300' : 'text-gray-300'} truncate font-mono path-text select-all ${isQueued ? 'line-through' : ''}"></div>
                        </div>
                        <div class="flex items-center">
                            ${actionsHtml}
                        </div>
                    `;

            row.querySelector('.path-text').textContent = file.path;
            row.querySelector('.path-text').title = file.path;
            
            const qBtn = row.querySelector('.queue-single-btn');
            if (qBtn) {
                qBtn.onclick = () => {
                    if (isQueued) {
                        removeFromQueue(file.id);
                    } else {
                        addToQueue(file.id, file.name, file.size, file.path);
                    }
                    const st = container.scrollTop;
                    renderDupeResults(results);
                    container.scrollTop = st;
                };
            }
            
            const kBtn = row.querySelector('.keep-this-btn');
            if (kBtn) {
                kBtn.onclick = () => {
                    // Swap this file to index 0
                    const currentKeep = group.files[0];
                    group.files[0] = file;
                    group.files[fileIndex] = currentKeep;
                    
                    if (deleteQueue.has(file.id)) {
                        removeFromQueue(file.id);
                    }
                    
                    // If any file in this group was queued, assume the user wants the old keep file queued
                    let groupHasQueued = false;
                    for (let f of group.files) {
                        if (deleteQueue.has(f.id)) groupHasQueued = true;
                    }
                    if (groupHasQueued) {
                        addToQueue(currentKeep.id, currentKeep.name, currentKeep.size, currentKeep.path);
                    }

                    const st = container.scrollTop;
                    renderDupeResults(results);
                    container.scrollTop = st;
                };
            }

            list.appendChild(row);
        });

        groupEl.appendChild(list);
        container.appendChild(groupEl);
    });
}

// ====== DELETE QUEUE LOGIC ======
function addToQueue(id, name, size, path) {
    if (isSystemFolder(path)) {
        const proceed = confirm(`CRITICAL WARNING: "${name}" appears to be a protected OS or application folder.\n\nDeleting files here can cause permanent damage to your computer.\n\nAre you absolutely sure you want to queue this for deletion?`);
        if (!proceed) return;
    }

    if (!deleteQueue.has(id)) {
        deleteQueue.set(id, { name, size, path });
        renderQueue();
    }
}

function removeFromQueue(id) {
    deleteQueue.delete(id);
    renderQueue();
}

async function loadDrives() {
    const res = await fetchAPI('/api/drives');
    if (!res) return;

    const grid = document.getElementById('drive-grid');
    grid.innerHTML = '';

    res.forEach(drive => {
        const isOffline = drive.offline;
        const pct = isOffline ? 0 : Math.round((drive.used / drive.total) * 100);
        const freeStr = isOffline ? "Offline" : `${formatBytes(drive.free)} free of ${formatBytes(drive.total)}`;
        const icon = drive.is_favorite
            ? `<svg class="w-6 h-6 text-purple-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z"></path></svg>`
            : `<svg class="w-6 h-6 text-blue-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"></path></svg>`;

        const el = document.createElement('div');
        el.className = `bg-white dark:bg-gray-800 rounded-xl p-5 shadow-sm hover:shadow-lg transition-all cursor-pointer border border-gray-200 dark:border-gray-700 flex flex-col group relative ${isOffline ? 'opacity-50 grayscale' : ''}`;

        el.innerHTML = `
            <div class="flex justify-between items-start mb-4">
                <div class="flex items-center space-x-3">
                    ${icon}
                    <div>
                        <h3 class="font-bold text-gray-900 dark:text-white">${drive.name}</h3>
                        <p class="text-xs text-gray-500 font-mono mt-0.5 truncate max-w-[200px]" title="${drive.path}">${drive.path}</p>
                    </div>
                </div>
                ${drive.is_favorite ? `<button class="fav-rm-btn text-gray-400 hover:text-red-500 transition-colors z-10"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path></svg></button>` : ''}
            </div>

            <div class="mt-auto">
                <div class="flex justify-between text-xs mb-1.5 font-medium ${pct > 90 ? 'text-red-500' : 'text-gray-500 dark:text-gray-400'}">
                    <span>${pct}% Used</span>
                    <span>${freeStr}</span>
                </div>
                <div class="w-full bg-gray-200 dark:bg-gray-700 rounded-full h-2.5 overflow-hidden">
                    <div class="h-2.5 rounded-full ${pct > 90 ? 'bg-red-500' : 'bg-blue-500'} transition-all" style="width: ${pct}%"></div>
                </div>
            </div>
        `;

        // Click the card to scan
        if (!isOffline) {
            el.onclick = () => requestScan(drive.path);
        }

        // Remove Favorite Button
        if (drive.is_favorite) {
            el.querySelector('.fav-rm-btn').onclick = async (e) => {
                e.stopPropagation();
                await fetchAPI('/api/favorites', { method: 'POST', headers:{'Content-Type': 'application/json'}, body: JSON.stringify({action: 'remove', path: drive.path})});
                loadDrives();
            };
        }

        grid.appendChild(el);
    });
    
    // Check for updates whenever we return to the drives screen
    checkUpdate();
}

async function promptAddFavorite() {
    const path = prompt("Enter the exact path to the Network Share or Folder (e.g., \n\\\\192.168.1.100\\Share or /Volumes/Storage):");
    if (!path) return;
    const name = prompt("Enter a friendly name for this location:", "My Network Drive");
    if (!name) return;

    await fetchAPI('/api/favorites', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'add', name: name, path: path })
    });
    loadDrives();
}

// ====== SCANNING LOGIC ======
async function requestScan(directPath = null) {
    document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');

    currentNodeId = null;
    parentNodeId = null;

    const options = directPath
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: directPath }) }
        : { method: 'POST' };

    const res = await fetchAPI('/api/select_dir', options);
    document.getElementById('btn-scan').classList.remove('opacity-50', 'cursor-wait');

    if (res && res.status === "scanning") {
        startPolling();
        document.getElementById('empty-state').classList.add('hidden');

        // Remove both opacity and pointer-events-none so the chart is clickable
        document.getElementById('chart-container').classList.remove('opacity-0', 'pointer-events-none');

        document.getElementById('nav-overlay').classList.remove('hidden');
        document.getElementById('btn-dupes').disabled = true;
    }
}

// ====== FEATURE 6: SYSTEM FOLDER WARNING ======
function isSystemFolder(path) {
    if (!path) return false;
    if (path === ":::SYSTEM_SPACE:::") return true; // Block our custom inaccessible space

    const p = path.toLowerCase().replace(/\\/g, '/');
    // Matches root system directories natively across Windows and Unix
    const sysRegex = /^([a-z]:)?\/(windows|program files|system|library|bin|sbin|usr)/;
    return sysRegex.test(p);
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

// ==========================================
// WINDOW MANAGEMENT CONTROLS
// ==========================================

function minimizeWindow() {
    // Check if pywebview is injected (prevents errors if running in a standard browser)
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.minimize();
    }
}

function maximizeWindow() {
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.toggle_maximize();
    }
}

function closeWindow() {
    if (window.pywebview && window.pywebview.api) {
        // Optional: Add a confirmation dialog here if a scan is active!
        window.pywebview.api.close();
    } else {
        // Fallback if testing in a regular web browser
        console.warn("Window close triggered, but pywebview is not active.");
    }
}

// ====== FEATURE: REVEAL IN OS ======
async function revealInOS(path) {
    await fetchAPI('/api/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: path })
    });
}

// ====== FEATURE: LIGHT/DARK MODE ======
function toggleTheme() {
    const html = document.documentElement;
    html.classList.toggle('dark');
    const isDark = html.classList.contains('dark');

    // Save preference
    localStorage.theme = isDark ? 'dark' : 'light';
    updateThemeIcon(isDark);

    // Re-initialize ECharts to match the new theme
    if (myChart) {
        echarts.dispose(document.getElementById('chart-container'));
        initChart();
        if (currentNodeId) loadNode(currentNodeId, false);
    }
}

function updateThemeIcon(isDark) {
    const btn = document.getElementById('theme-toggle');
    if (!btn) return;
    if (isDark) {
        // Sun Icon for Dark Mode (Clicking makes it light)
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path></svg>`;
    } else {
        // Moon Icon for Light Mode (Clicking makes it dark)
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path></svg>`;
    }
}

document.addEventListener('DOMContentLoaded', () => {

    // Check local storage for theme preference
    if (localStorage.theme === 'dark' || (!('theme' in localStorage) && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
        document.documentElement.classList.add('dark');
    } else {
        document.documentElement.classList.remove('dark');
    }
    updateThemeIcon(document.documentElement.classList.contains('dark'));

    initChart();
    initDragAndDrop();

    loadDrives();

    // 2. Chameleon Header Logic (Morphs UI for macOS users)
    const isMac = navigator.userAgent.toLowerCase().includes('mac');
    const header = document.getElementById('app-header');
    const controls = document.getElementById('window-controls');
    const title = document.getElementById('header-title');

    if (isMac && header && controls && title) {
        // Move controls to the far left side of the header
        header.insertBefore(controls, title);

        // Adjust styling so the border separates controls from the title correctly
        controls.classList.remove('ml-4', 'pl-4', 'border-l');
        controls.classList.add('mr-4', 'pr-4', 'border-r');

        // Grab the individual buttons
        const btnMin = document.getElementById('btn-win-min');
        const btnMax = document.getElementById('btn-win-max');
        const btnClose = document.getElementById('btn-win-close');

        // Reorder them to Mac standard: Close -> Minimize -> Maximize
        controls.appendChild(btnClose);
        controls.appendChild(btnMin);
        controls.appendChild(btnMax);

        // Restyle them into Mac "Traffic Lights"
        const macBtnBaseClass = "w-3 h-3 rounded-full flex items-center justify-center text-transparent hover:text-black/60 transition-colors shadow-inner";

        btnClose.className = `${macBtnBaseClass} bg-[#ff5f56] hover:bg-[#ff5f56]`;
        btnMin.className   = `${macBtnBaseClass} bg-[#ffbd2e] hover:bg-[#ffbd2e]`;
        btnMax.className   = `${macBtnBaseClass} bg-[#27c93f] hover:bg-[#27c93f]`;

        // Update SVGs to be tiny inner-icons for the traffic lights
        btnClose.innerHTML = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M6 18L18 6M6 6l12 12"></path></svg>`;
        btnMin.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="4" d="M20 12H4"></path></svg>`;
        btnMax.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M12 4v16m8-8H4"></path></svg>`;
    }
});

// ====== SETTINGS AND UPDATES LOGIC ======

async function openSettings() {
    const res = await fetchAPI('/api/settings');
    if (res) {
        document.getElementById('update-path-input').value = res.update_path || "";
        const versionEl = document.getElementById('settings-app-version');
        if (versionEl && res.version) {
            versionEl.innerText = `v${res.version}`;
        }
    }
    document.getElementById('settings-modal').classList.remove('hidden');
}

function closeSettings() {
    document.getElementById('settings-modal').classList.add('hidden');
}

async function saveSettings() {
    const path = document.getElementById('update-path-input').value;
    const res = await fetchAPI('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ update_path: path })
    });
    if (res && res.success) {
        closeSettings();
        checkUpdate(); // Check for updates after saving new path
    }
}

async function checkUpdate() {
    const res = await fetchAPI('/api/update/check');
    if (res && res.update_available) {
        const banner = document.getElementById('update-banner');
        if (banner) {
            banner.classList.remove('hidden');
            document.getElementById('update-version-text').innerText = `Version ${res.latest_version} is available.`;
        }
    }
}

async function applyUpdate() {
    const overlay = document.getElementById('update-progress-overlay');
    const setIcon = (id, html, classes) => {
        const el = document.getElementById(id);
        if (el) {
            el.innerHTML = html;
            el.className = `flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${classes}`;
        }
    };
    const spinnerHtml = '<i class="fas fa-spinner fa-spin text-sm"></i>';
    const checkHtml = '<i class="fas fa-check text-sm"></i>';
    const activeClass = 'bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400';
    const doneClass = 'bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400';
    const defaultClass = 'bg-gray-200 dark:bg-gray-700 text-gray-500';

    if (overlay) {
        overlay.classList.remove('hidden');
        
        document.getElementById('update-step-downloading').classList.remove('opacity-50');
        document.getElementById('update-step-installing').classList.add('opacity-50');
        document.getElementById('update-step-restarting').classList.add('opacity-50');
        
        setIcon('icon-downloading', spinnerHtml, activeClass);
        setIcon('icon-installing', '<i class="fas fa-box-open text-sm"></i>', defaultClass);
        setIcon('icon-restarting', '<i class="fas fa-sync-alt text-sm"></i>', defaultClass);
        document.getElementById('update-error-container').classList.add('hidden');
    }
    
    await fetchAPI('/api/update/apply', { method: 'POST' });
    
    let retryCount = 0;
    const pollInterval = setInterval(async () => {
        try {
            const res = await fetchAPI('/api/update/status');
            if (!res) return;
            
            const msgEl = document.getElementById('update-status-message');
            if (msgEl) msgEl.innerText = res.message;
            
            if (res.state === 'error') {
                clearInterval(pollInterval);
                document.getElementById('update-error-container').classList.remove('hidden');
                document.getElementById('update-error-message').innerText = res.message;
                setIcon('icon-downloading', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                return;
            }
            
            if (res.state === 'downloading') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                setIcon('icon-downloading', spinnerHtml, activeClass);
            } else if (res.state === 'installing') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', spinnerHtml, activeClass);
            } else if (res.state === 'restarting') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                document.getElementById('update-step-restarting').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', checkHtml, doneClass);
                setIcon('icon-restarting', spinnerHtml, activeClass);
                
                clearInterval(pollInterval);
                
                // Wait for the restart
                setTimeout(() => {
                    window.location.reload();
                }, 4000);
            }
        } catch (e) {
            // Server might be down during restart, retry reloading
            retryCount++;
            if (retryCount > 3) {
                window.location.reload();
            }
        }
    }, 1000);
}
