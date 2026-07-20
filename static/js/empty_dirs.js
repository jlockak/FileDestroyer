// --- Empty Directories Logic ---

let emptyDirsList = [];

function openEmptyDirsModal() {
    document.getElementById('empty-dirs-modal').classList.remove('hidden');
}

function closeEmptyDirsModal() {
    document.getElementById('empty-dirs-modal').classList.add('hidden');
}

async function startEmptyDirsScan() {
    // Determine the root path from the currently loaded chart
    if (!latestCategories && !currentNodeId) {
        // Fallback if no chart is loaded, let backend prompt for native dir
        await executeEmptyDirsScan(null);
    } else {
        // Fetch root path from current scan
        const res = await fetchAPI('/api/status');
        if (res && res.root_id) {
            const rootNode = await fetchAPI(`/api/node?id=${res.root_id}`);
            if (rootNode) {
                await executeEmptyDirsScan(rootNode.path);
            } else {
                await executeEmptyDirsScan(null);
            }
        } else {
            await executeEmptyDirsScan(null);
        }
    }
}

async function executeEmptyDirsScan(path) {
    document.getElementById('btn-empty-dirs-scan').disabled = true;
    document.getElementById('empty-dirs-status').classList.remove('hidden');
    document.getElementById('empty-dirs-actions').classList.add('hidden');
    document.getElementById('empty-dirs-select-all').checked = false;
    document.getElementById('empty-dirs-list').innerHTML = '';
    emptyDirsList = [];
    document.getElementById('btn-empty-dirs-delete').disabled = true;

    const options = path ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path }) } : { method: 'POST' };
    const res = await fetchAPI('/api/empty_dirs/start', options);

    if (res && res.status === "scanning") {
        pollEmptyDirs();
    } else {
        document.getElementById('btn-empty-dirs-scan').disabled = false;
        document.getElementById('empty-dirs-status').classList.add('hidden');
    }
}

function pollEmptyDirs() {
    if (emptyDirsPollInterval) clearInterval(emptyDirsPollInterval);
    
    emptyDirsPollInterval = setInterval(async () => {
        const status = await fetchAPI('/api/empty_dirs/status');
        if (!status) return;

        document.getElementById('empty-dirs-scanned-count').innerText = status.scanned_count;

        if (!status.is_scanning) {
            clearInterval(emptyDirsPollInterval);
            document.getElementById('btn-empty-dirs-scan').disabled = false;
            document.getElementById('empty-dirs-status').classList.add('hidden');
            emptyDirsList = status.results;
            renderEmptyDirs();
        }
    }, 1000);
}

function escapeHtml(unsafe) {
    return (unsafe || '').toString()
         .replace(/&/g, "&amp;")
         .replace(/</g, "&lt;")
         .replace(/>/g, "&gt;")
         .replace(/"/g, "&quot;")
         .replace(/'/g, "&#039;");
}

function renderEmptyDirs() {
    const container = document.getElementById('empty-dirs-list');
    container.innerHTML = '';
    
    if (emptyDirsList.length === 0) {
        container.innerHTML = '<div class="text-gray-500 text-sm italic p-4">No empty folders found.</div>';
        return;
    }

    document.getElementById('empty-dirs-actions').classList.remove('hidden');

    emptyDirsList.forEach((dirPath, idx) => {
        const el = document.createElement('div');
        el.className = "flex items-center justify-between p-2 hover:bg-gray-100 dark:hover:bg-gray-800 rounded group transition-colors";
        
        // Ensure paths display consistently
        const displayPath = dirPath.replace(/\\\\/g, '\\');
        const safePath = escapeHtml(displayPath);
        
        // Escape for the inline JS onclick handler
        const jsSafePath = displayPath.replace(/\\/g, '\\\\').replace(/'/g, "\\'");
        
        el.innerHTML = `
            <div class="flex items-center truncate">
                <input type="checkbox" id="empty-dir-${idx}" data-path="${safePath}" class="w-4 h-4 text-blue-600 bg-gray-100 border-gray-300 rounded focus:ring-blue-500 dark:focus:ring-blue-600 dark:ring-offset-gray-800 focus:ring-2 dark:bg-gray-700 dark:border-gray-600 mr-3 empty-dir-checkbox">
                <label for="empty-dir-${idx}" class="text-sm text-gray-700 dark:text-gray-300 truncate cursor-pointer font-mono" title="${safePath}">
                    ${safePath}
                </label>
            </div>
            <button onclick="revealEmptyDir('${jsSafePath}')" class="opacity-0 group-hover:opacity-100 p-1 text-gray-500 hover:text-blue-500 transition-all">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"></path><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"></path></svg>
            </button>
        `;
        container.appendChild(el);
    });

    const checkboxes = document.querySelectorAll('.empty-dir-checkbox');
    checkboxes.forEach(cb => {
        cb.addEventListener('change', updateEmptyDirsDeleteButton);
    });
}

function updateEmptyDirsDeleteButton() {
    const total = document.querySelectorAll('.empty-dir-checkbox').length;
    const checked = document.querySelectorAll('.empty-dir-checkbox:checked').length;
    
    document.getElementById('btn-empty-dirs-delete').disabled = checked === 0;
    
    // Sync the select all checkbox state
    const selectAllCb = document.getElementById('empty-dirs-select-all');
    if (total > 0) {
        selectAllCb.checked = (checked === total);
        selectAllCb.indeterminate = (checked > 0 && checked < total);
    }
}

function toggleAllEmptyDirs() {
    const isChecked = document.getElementById('empty-dirs-select-all').checked;
    const checkboxes = document.querySelectorAll('.empty-dir-checkbox');
    checkboxes.forEach(cb => {
        cb.checked = isChecked;
    });
    updateEmptyDirsDeleteButton();
}

async function revealEmptyDir(path) {
    await fetchAPI('/api/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: path })
    });
}

async function deleteEmptyDirs() {
    const checkboxes = document.querySelectorAll('.empty-dir-checkbox:checked');
    const pathsToDelete = Array.from(checkboxes).map(cb => cb.getAttribute('data-path'));
    
    if (pathsToDelete.length === 0) return;

    const btn = document.getElementById('btn-empty-dirs-delete');
    btn.disabled = true;
    const oldText = btn.innerText;
    btn.innerText = "Deleting...";

    // We can use the existing /api/delete endpoint which accepts a single path, or loop.
    // It's safer to loop in JS since it's an array of paths.
    for (const path of pathsToDelete) {
        if (isSystemFolder(path)) continue;
        await fetchAPI('/api/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: path, permanent: true }) // use permanent true for empty dirs
        });
    }

    // Refresh the list by re-scanning
    await startEmptyDirsScan();
    
    btn.innerText = oldText;
}
