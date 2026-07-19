// ====== SCANNING LOGIC ======
async function requestScan(directPath = null) {
    document.getElementById('btn-scan').classList.add('opacity-50', 'cursor-wait');

    currentNodeId = null;
    parentNodeId = null;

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
