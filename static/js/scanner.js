/**
 * Initiates a disk scan request to the Python backend.
 * Handles UI state transitions such as displaying the scanning indicator and locking out
 * other features (like the duplicate finder) until the scan is complete.
 * 
 * @param {string|null} directPath - An optional absolute path to scan directly, bypassing the OS folder selector.
 */
async function requestScan(directPath = null) {
    document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');

    // Reset current navigation context
    currentNodeId = null;
    parentNodeId = null;

    // Determine if we are invoking the native OS picker or scanning a specific target directly
    const options = directPath
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: directPath }) }
        : { method: 'POST' };

    const res = await fetchAPI('/api/select_dir', options);
    document.getElementById('btn-scan').classList.remove('opacity-50', 'cursor-wait');

    if (res && res.status === "scanning") {
        startPolling();
        document.getElementById('empty-state').classList.add('hidden');

        // Reveal the main application workspace
        document.getElementById('chart-container').classList.remove('opacity-0', 'pointer-events-none');
        document.getElementById('nav-overlay').classList.remove('hidden');

        // Disable heavy operations like Duplicate Finder while a scan is actively running
        document.getElementById('btn-dupes').disabled = true;
    }
}

/**
 * Signals the backend to abort the currently running disk scan.
 * Gracefully waits for the backend thread to acknowledge the cancellation.
 */
async function cancelScan() {
    document.getElementById('btn-cancel').classList.add('opacity-50', 'cursor-wait');
    document.getElementById('status-text').innerText = "Cancelling...";
    await fetchAPI('/api/cancel_scan', { method: 'POST' });
}

/**
 * Periodically polls the backend for the status of an ongoing disk scan.
 * Updates the user interface with the current number of files processed and 
 * dynamically refreshes the chart visualization as data streams in.
 */
function startPolling() {
    // Clear any existing intervals to prevent duplicate polling loops
    if (pollInterval) clearInterval(pollInterval);

    const statusInd = document.getElementById('status-indicator');
    const statusText = document.getElementById('status-text');
    statusInd.classList.remove('opacity-0');

    // Swap the main toolbar action button from 'Scan' to 'Cancel'
    document.getElementById('btn-scan').classList.add('hidden');
    document.getElementById('btn-cancel').classList.remove('hidden', 'opacity-50', 'cursor-wait');

    pollInterval = setInterval(async () => {
        const status = await fetchAPI('/api/status');
        if (!status) return;

        statusText.innerText = `Scanned ${status.scanned_count} files...`;
        
        if (status.categories) {
            latestCategories = status.categories;
        }

        // Update the live visualization if data is available
        if (status.root_id && !currentNodeId) {
            loadNode(status.root_id);
        } else if (currentNodeId) {
            loadNode(currentNodeId, false); // false disables ECharts animations for smoother live updates
        }

        // Handle scan completion or cancellation
        if (!status.is_scanning) {
            clearInterval(pollInterval);
            statusInd.classList.add('opacity-0');
            
            // Perform one final render to ensure all data is fully synchronized
            if (currentNodeId) loadNode(currentNodeId, false);

            // Re-enable blocked features if the scan produced valid data
            if (status.root_id) {
                document.getElementById('btn-dupes').disabled = false;
            }

            // Restore the toolbar state
            document.getElementById('btn-scan').classList.remove('hidden');
            document.getElementById('btn-cancel').classList.add('hidden');
            document.getElementById('btn-file-types').disabled = false;
            document.getElementById('btn-empty-dirs').disabled = false;
        }
    }, 1500); // Polling interval set to 1.5 seconds for a balance of responsiveness and low overhead
}
