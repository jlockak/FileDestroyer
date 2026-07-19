/**
 * Safely adds a file or directory to the pending deletion queue.
 * Includes explicit validation to warn users if they attempt to delete core OS or application files.
 * 
 * @param {string} id - The internal database ID of the node.
 * @param {string} name - The human-readable name of the file/folder.
 * @param {number} size - The byte size of the node.
 * @param {string} path - The absolute physical path on disk.
 */
function addToQueue(id, name, size, path) {
    if (isSystemFolder(path)) {
        const proceed = confirm(`CRITICAL WARNING: "${name}" appears to be a protected OS or application folder.\n\nDeleting files here can cause permanent damage to your computer.\n\nAre you absolutely sure you want to queue this for deletion?`);
        if (!proceed) return;
    }

    if (!deleteQueue.has(id)) {
        deleteQueue.set(id, { name, size, path });
        renderQueue(); // Trigger a UI refresh to reflect the new state
    }
}

/**
 * Removes a previously queued node from the deletion staging area.
 * 
 * @param {string} id - The internal database ID of the node to remove.
 */
function removeFromQueue(id) {
    deleteQueue.delete(id);
    renderQueue();
}

/**
 * Re-renders the bottom-pane deletion queue UI.
 * Calculates total staged data size and enables/disables the execute buttons dynamically.
 */
function renderQueue() {
    const container = document.getElementById('queue-list');
    container.innerHTML = '';

    let totalSize = 0;
    deleteQueue.forEach((item, id) => {
        totalSize += item.size;
        
        // Clone the template fragment to ensure high-performance rendering
        const tpl = document.getElementById('tpl-queue-item');
        const el = tpl.content.cloneNode(true).firstElementChild;

        el.querySelector('.path-container').title = item.path;
        el.querySelector('.item-name').textContent = item.name;
        el.querySelector('.item-size').textContent = formatBytes(item.size);

        // Bind quick actions natively to the DOM node
        el.querySelector('.reveal-btn').onclick = (e) => { e.stopPropagation(); revealInOS(item.path); };
        el.querySelector('.remove-btn').onclick = (e) => { e.stopPropagation(); removeFromQueue(id); };

        container.appendChild(el);
    });

    // Update global footer statistics
    document.getElementById('queue-count').innerText = deleteQueue.size;
    document.getElementById('queue-size').innerText = formatBytes(totalSize);

    // Disable execution buttons if the queue is fully drained
    const hasItems = deleteQueue.size > 0;
    document.getElementById('btn-trash').disabled = !hasItems;
    document.getElementById('btn-delete').disabled = !hasItems;
}

/**
 * Submits the current deletion queue to the Python backend for processing.
 * 
 * @param {boolean} permanent - If true, files bypass the system Recycle Bin and are hard-deleted.
 */
async function executeDelete(permanent) {
    if (deleteQueue.size === 0) return;

    const msg = permanent
        ? `Permanently delete ${deleteQueue.size} items? This bypasses the recycle bin!`
        : `Move ${deleteQueue.size} items to the trash?`;

    // Ensure the user understands the gravity of the action before proceeding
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
        
        // Refresh the current directory view to immediately remove the deleted nodes
        if (currentNodeId) loadNode(currentNodeId);
    } else {
        alert("An error occurred during deletion.");
    }
}

/**
 * Initializes the HTML5 Drag-and-Drop API listeners for the queue panel container.
 * This allows users to physically drag rows from the navigation list directly into the bottom pane.
 */
function initDragAndDrop() {
    const qc = document.getElementById('queue-container');

    qc.ondragover = (e) => {
        e.preventDefault(); // Necessary to allow dropping
        e.dataTransfer.dropEffect = 'copy';
        
        // Provide visual feedback that the drop target is active
        qc.classList.add('bg-gray-800', 'border-red-500/70');
    };

    qc.ondragleave = (e) => {
        // Remove visual feedback if the cursor leaves the target area
        qc.classList.remove('bg-gray-800', 'border-red-500/70');
    };

    qc.ondrop = (e) => {
        e.preventDefault();
        qc.classList.remove('bg-gray-800', 'border-red-500/70');
        
        const dataStr = e.dataTransfer.getData('application/json');
        if (dataStr) {
            try {
                // Parse the payload serialized during the dragstart event
                const item = JSON.parse(dataStr);
                addToQueue(item.id, item.name, item.size, item.path);
            } catch (err) {
                console.error("Drop Error:", err);
            }
        }
    };
}
