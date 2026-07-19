/**
 * Navigates one level up in the directory hierarchy if a parent folder exists.
 */
function goUp() {
    if (parentNodeId) loadNode(parentNodeId);
}

/**
 * Resets the application state back to the main dashboard view.
 * Cancels any active scans, clears rendering artifacts, and triggers a refresh of the 
 * available physical and network drives.
 */
async function returnToHome() {
    // 1. Cancel any active scans gracefully in the background
    const status = await fetchAPI('/api/status');
    if (status && status.is_scanning) {
        cancelScan();
    }

    // 2. Hide chart and navigation overlay elements
    document.getElementById('chart-container').classList.add('opacity-0', 'pointer-events-none');
    document.getElementById('nav-overlay').classList.add('hidden');

    // 3. Clear ECharts to free memory and prevent ghost data flashes on the next scan
    if (myChart) myChart.clear();

    // 4. Reset the details panel UI to its default empty state
    document.getElementById('details-title').innerText = "Contents";
    document.getElementById('details-size').innerText = "0 B";
    document.getElementById('details-list').innerHTML = '';
    document.getElementById('current-path').innerText = '';

    // 5. Reset global JS state tracking variables
    currentNodeId = null;
    parentNodeId = null;
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
    
    // Reset top navbar UI status indicators
    document.getElementById('status-indicator').classList.add('opacity-0');
    document.getElementById('btn-cancel').classList.add('hidden');
    document.getElementById('btn-scan').classList.remove('hidden');

    // 6. Reveal the main dashboard and dynamically load drives
    document.getElementById('empty-state').classList.remove('hidden');
    document.getElementById('chart-center-text').classList.add('opacity-0');

    loadDrives();
}

/**
 * Loads a specific directory node and renders both its ECharts sunburst representation
 * and its list representation in the right-hand sidebar.
 * 
 * @param {string} nodeId - The unique identifier of the node to load.
 * @param {boolean} [animate=true] - Whether to animate the ECharts transition (disable for live-polling updates).
 */
async function loadNode(nodeId, animate = true) {
    const data = await fetchAPI(`/api/node?id=${nodeId}`);
    if (!data) return;

    currentNodeId = data.id;
    parentNodeId = data.parent_id;

    // Update the sidebar metadata headers
    document.getElementById('details-title').innerText = data.name;
    document.getElementById('details-title').title = data.path;
    document.getElementById('details-size').innerText = formatBytes(data.size);
    document.getElementById('current-path').innerText = data.path;

    // Inject contextual data into the central "Donut Hole" of the sunburst chart
    document.getElementById('center-title').innerText = data.name;
    document.getElementById('center-size').innerText = formatBytes(data.size);
    document.getElementById('chart-center-text').classList.remove('opacity-0');

    renderDetailsList(data.list_data);
    renderChart(data, animate);
}

/**
 * Constructs the HTML for the sidebar list displaying the contents of the currently active directory.
 * Configures drag-and-drop bindings for each individual file/folder element.
 * 
 * @param {Array<Object>} items - A list of children (files and folders) belonging to the current directory.
 */
function renderDetailsList(items) {
    const container = document.getElementById('details-list');
    container.innerHTML = '';

    if (items.length === 0) {
        container.innerHTML = '<div class="text-gray-500 text-sm text-center mt-4 italic">Empty Folder</div>';
        return;
    }

    items.forEach((item, index) => {
        const tpl = document.getElementById('tpl-details-list-item');
        const el = tpl.content.cloneNode(true).firstElementChild;

        // Apply alternating background colors for visual distinction (Zebra Striping)
        const zebraClass = index % 2 === 0 ? 'bg-transparent' : 'bg-gray-100/50 dark:bg-gray-800/30';
        el.className += ` ${zebraClass}`;

        // Initialize drag-and-drop behaviors natively
        el.draggable = true;
        el.title = "Drag item to queue or click to navigate";
        el.ondragstart = (e) => {
            e.dataTransfer.setData('application/json', JSON.stringify({ id: item.id, name: item.name, size: item.size, path: item.path }));
            e.dataTransfer.effectAllowed = 'copy';
        };

        // Render a color swatch that corresponds directly to the ECharts segment color
        const color = CHART_COLORS[index % CHART_COLORS.length];
        el.querySelector('.swatch-container').innerHTML = `<div class="w-3 h-3 rounded-full shadow-sm" style="background-color: ${color}"></div>`;

        // Render either a folder icon or a generic file icon
        const icon = item.is_dir
            ? '<svg class="w-5 h-5 text-blue-500 dark:text-blue-400" fill="currentColor" viewBox="0 0 20 20"><path d="M2 6a2 2 0 012-2h5l2 2h5a2 2 0 012 2v6a2 2 0 01-2 2H4a2 2 0 01-2-2V6z"></path></svg>'
            : '<svg class="w-5 h-5 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"></path></svg>';
        el.querySelector('.icon-container').innerHTML = icon;

        el.querySelector('.item-name').textContent = item.name;
        el.querySelector('.item-size').textContent = formatBytes(item.size);
        
        // Setup interaction handlers for the row actions
        el.querySelector('.node-link').onclick = () => { if (item.is_dir) loadNode(item.id); };
        el.querySelector('.reveal-btn').onclick = (e) => { e.stopPropagation(); revealInOS(item.path); };
        el.querySelector('.queue-btn').onclick = (e) => { e.stopPropagation(); addToQueue(item.id, item.name, item.size, item.path); };

        container.appendChild(el);
    });
}

/**
 * Fetches available physical drives and configured network locations from the backend,
 * and renders them as clickable interactive cards on the home dashboard.
 */
async function loadDrives() {
    const res = await fetchAPI('/api/drives');
    if (!res) return;

    const grid = document.getElementById('drive-grid');
    grid.innerHTML = '';

    res.forEach(drive => {
        const isOffline = drive.offline;
        const pct = isOffline ? 0 : Math.round((drive.used / drive.total) * 100);
        const freeStr = isOffline ? "Offline" : `${formatBytes(drive.free)} free of ${formatBytes(drive.total)}`;
        
        // Render a purple star for network favorites, otherwise a standard blue drive icon
        const icon = drive.is_favorite
            ? `<svg class="w-6 h-6 text-purple-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 15a4 4 0 004 4h9a5 5 0 10-.1-9.999 5.002 5.002 0 10-9.78 2.096A4.001 4.001 0 003 15z"></path></svg>`
            : `<svg class="w-6 h-6 text-blue-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"></path></svg>`;

        const tpl = document.getElementById('tpl-drive-card');
        const el = tpl.content.cloneNode(true).firstElementChild;
        
        // Dim the card if the network drive cannot be reached
        if (isOffline) el.className += ' opacity-50 grayscale';
        
        el.querySelector('.drive-icon-container').innerHTML = icon;
        el.querySelector('.drive-name').textContent = drive.name;
        
        const pathEl = el.querySelector('.drive-path');
        pathEl.textContent = drive.path;
        pathEl.title = drive.path;
        
        if (drive.is_favorite) {
            el.querySelector('.fav-rm-btn').classList.remove('hidden');
        }
        
        // Highlight critical capacity thresholds in red
        const statsText = el.querySelector('.drive-stats-text');
        if (pct > 90) {
            statsText.classList.remove('text-gray-500', 'dark:text-gray-400');
            statsText.classList.add('text-red-500');
        }
        el.querySelector('.drive-pct-text').textContent = `${pct}% Used`;
        el.querySelector('.drive-free-text').textContent = freeStr;
        
        const pctBar = el.querySelector('.drive-pct-bar');
        pctBar.classList.add(pct > 90 ? 'bg-red-500' : 'bg-blue-500');
        pctBar.style.width = `${pct}%`;

        // Bind the scan trigger to the card
        if (!isOffline) {
            el.onclick = () => requestScan(drive.path);
        }

        // Bind the removal action for custom network favorites
        if (drive.is_favorite) {
            el.querySelector('.fav-rm-btn').onclick = async (e) => {
                e.stopPropagation(); // Prevent the click from simultaneously triggering a scan
                await fetchAPI('/api/favorites', { method: 'POST', headers:{'Content-Type': 'application/json'}, body: JSON.stringify({action: 'remove', path: drive.path})});
                loadDrives();
            };
        }

        grid.appendChild(el);
    });
    
    // Always ping the backend for updates when returning to the dashboard
    checkUpdate();
}

/**
 * Triggers native browser prompts to securely query the user for a custom network share path
 * and a friendly display name, then saves it to the persistent favorites database.
 */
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
