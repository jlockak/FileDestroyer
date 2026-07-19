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

function renderQueue() {
    const container = document.getElementById('queue-list');
    container.innerHTML = '';

    let totalSize = 0;
    deleteQueue.forEach((item, id) => {
        totalSize += item.size;
        const tpl = document.getElementById('tpl-queue-item');
        const el = tpl.content.cloneNode(true).firstElementChild;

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
