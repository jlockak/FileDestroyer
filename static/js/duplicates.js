/**
 * Triggers the duplicate file detection algorithm.
 * Opens the duplicate finder modal and begins heavily polling the backend for cryptographic hashing progress.
 */
async function openDupeModal() {
    document.getElementById('dupe-modal').classList.remove('hidden');
    const content = document.getElementById('dupe-content');
    
    // Set initial loading state
    content.innerHTML = '<div class="text-center mt-20 text-gray-400 text-lg">Initializing Algorithm...</div>';

    // Kick off the background thread on the server
    await fetchAPI('/api/dupes/start', { method: 'POST' });

    // Poll the backend rapidly to provide smooth UI feedback on the hashing progress
    if (dupePollInterval) clearInterval(dupePollInterval);
    dupePollInterval = setInterval(async () => {
        const status = await fetchAPI('/api/dupes/status');
        if (!status) return;

        if (status.is_running) {
            let pct = status.total > 0 ? Math.round((status.progress / status.total) * 100) : 0;
            
            // Render a smooth CSS-driven loading bar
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
            // Algorithm has finished
            clearInterval(dupePollInterval);
            renderDupeResults(status.results);
        }
    }, 1000);
}

/**
 * Closes the duplicate finder modal and gracefully halts any active polling intervals.
 */
function closeDupeModal() {
    document.getElementById('dupe-modal').classList.add('hidden');
    if (dupePollInterval) clearInterval(dupePollInterval);
}

/**
 * Parses the raw cryptographic matches from the backend and renders them into an interactive grouped list.
 * 
 * @param {Array<Object>} results - A list of duplicate groups, where each group contains an array of identical files.
 */
function renderDupeResults(results) {
    const container = document.getElementById('dupe-content');
    container.innerHTML = '';

    // Handle the empty state elegantly
    if (results.length === 0) {
        container.innerHTML = `
                    <div class="flex flex-col items-center justify-center h-full text-gray-500 mt-20">
                        <svg class="w-24 h-24 mb-4 opacity-50" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"></path></svg>
                        <h3 class="text-2xl font-bold text-gray-300">No duplicates found!</h3>
                        <p class="mt-2">Your drive is remarkably clean.</p>
                    </div>`;
        return;
    }

    // Calculate total potential disk space savings by summing all (N-1) files per group
    let totalWasted = 0;
    results.forEach(group => {
        totalWasted += group.size * (group.files.length - 1);
    });

    // Render the global statistics header
    const tplStats = document.getElementById('tpl-dupe-stats-header');
    const statsHeader = tplStats.content.cloneNode(true).firstElementChild;
    statsHeader.querySelector('.stats-title').textContent = `Found ${results.length} Identical Groups`;
    statsHeader.querySelector('.stats-savings').textContent = formatBytes(totalWasted);
    container.appendChild(statsHeader);

    // Master Queue All action - Targets every extraneous file across all groups
    statsHeader.querySelector('#master-queue-all-btn').onclick = () => {
        results.forEach(g => {
            // Skip index 0 to ensure one copy is always preserved
            for (let i = 1; i < g.files.length; i++) {
                addToQueue(g.files[i].id, g.files[i].name, g.files[i].size, g.files[i].path);
            }
        });
        
        // Retain scroll position while forcibly re-rendering to update UI states
        const st = container.scrollTop;
        renderDupeResults(results);
        container.scrollTop = st;
    };

    // Render individual duplicate clusters
    results.forEach((group, index) => {
        const tplGroup = document.getElementById('tpl-dupe-group');
        const groupEl = tplGroup.content.cloneNode(true).firstElementChild;
        groupEl.querySelector('.group-number').textContent = `GROUP ${index + 1}`;
        groupEl.querySelector('.group-size').textContent = `${formatBytes(group.size)} each`;

        const header = groupEl.querySelector('.bg-gray-800\\/80');

        // Queue All Action for this specific cluster
        header.querySelector('.queue-all-btn').onclick = () => {
            for (let i = 1; i < group.files.length; i++) {
                const file = group.files[i];
                addToQueue(file.id, file.name, file.size, file.path);
            }
            const st = container.scrollTop;
            renderDupeResults(results);
            container.scrollTop = st;
        };

        const list = groupEl.querySelector('.group-list');

        // Render individual file rows within the cluster
        group.files.forEach((file, fileIndex) => {
            const isKept = (fileIndex === 0);
            const isQueued = deleteQueue.has(file.id);

            const tplRow = document.getElementById('tpl-dupe-file-row');
            const row = tplRow.content.cloneNode(true).firstElementChild;
            
            // Apply visual indicators based on the current state of the file
            row.className += ` ${isQueued ? 'bg-gray-800/40 opacity-50' : (isKept ? 'bg-green-900/10' : 'hover:bg-gray-800')}`;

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

            const pathText = row.querySelector('.path-text');
            const rowIcon = row.querySelector('.row-icon');
            
            // Adjust typography and icon colors
            if (isKept) {
                rowIcon.classList.add('text-green-500');
                pathText.classList.add('text-green-300');
            } else {
                rowIcon.classList.add('text-gray-500');
                pathText.classList.add('text-gray-300');
                if (isQueued) pathText.classList.add('line-through'); // Strike out queued files
            }
            
            row.querySelector('.row-actions').innerHTML = actionsHtml;
            row.querySelector('.path-text').textContent = file.path;
            row.querySelector('.path-text').title = file.path;
            
            // Bind toggle logic for adding/removing individual items from the queue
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
            
            // Allow users to swap which file is preserved (the master file at index 0)
            const kBtn = row.querySelector('.keep-this-btn');
            if (kBtn) {
                kBtn.onclick = () => {
                    // Swap this file to index 0 (The designated 'Kept' slot)
                    const currentKeep = group.files[0];
                    group.files[0] = file;
                    group.files[fileIndex] = currentKeep;
                    
                    // If the newly designated keep file was queued, unqueue it
                    if (deleteQueue.has(file.id)) {
                        removeFromQueue(file.id);
                    }
                    
                    // If any file in this group was previously queued, assume the user wants 
                    // the newly demoted file to be queued in its place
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

        container.appendChild(groupEl);
    });
}
