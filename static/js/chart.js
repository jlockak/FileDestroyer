/**
 * Initializes the ECharts sunburst visualization.
 * Configures event listeners for chart interactions, including custom drag-and-drop mechanics
 * to allow dragging chart segments directly into the deletion queue.
 */
function initChart() {
    const chartDom = document.getElementById('chart-container');
    const isDark = document.documentElement.classList.contains('dark');
    
    // Initialize the chart instance with the appropriate color theme
    myChart = echarts.init(chartDom, isDark ? 'dark' : 'light');
    window.addEventListener('resize', () => myChart.resize());

    // 1. Chart Mousedown - Captures the start of a potential drag action
    myChart.on('mousedown', function (params) {
        if (params.data && params.data.nodeId) {
            chartDragData = params.data;
            startX = params.event.event.clientX;
            startY = params.event.event.clientY;
            isDragging = false;
        }
    });

    // 2. Chart Click - Navigates deeper into the clicked directory if not dragging
    myChart.on('click', function (params) {
        if (isDragging) return; // Prevent navigation if the user was just dragging the node
        if (params.data && params.data.nodeId) {
            loadNode(params.data.nodeId);
        }
    });

    // 3. Global Mouse Move - Handles the visual rendering of the floating drag ghost
    window.addEventListener('mousemove', (e) => {
        if (chartDragData && e.buttons === 1) { // Left mouse button is currently held down
            if (e.cancelable) e.preventDefault(); // Safely prevent native text selection or image dragging

            // Determine if the mouse has moved far enough to constitute a deliberate drag
            const dist = Math.hypot(e.clientX - startX, e.clientY - startY);
            if (dist > 5) {
                isDragging = true;

                // Create the floating visual indicator if it hasn't been instantiated yet
                if (!dragGhost) {
                    const tpl = document.getElementById('tpl-drag-ghost');
                    dragGhost = tpl.content.cloneNode(true).firstElementChild;
                    dragGhost.querySelector('.ghost-text').textContent = `Queue: ${chartDragData.name}`;
                    document.body.appendChild(dragGhost);
                }

                // Snap the ghost slightly offset from the user's cursor
                dragGhost.style.left = (e.clientX + 15) + 'px';
                dragGhost.style.top = (e.clientY + 15) + 'px';

                // Check for intersection with the Queue container to provide hover feedback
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
    }, { passive: false }); // Requires passive: false to allow e.preventDefault()

    // 4. Global Mouse Up - Finalizes the drop action
    window.addEventListener('mouseup', (e) => {
        if (isDragging && chartDragData && dragGhost) {
            const qc = document.getElementById('queue-container');
            const rect = qc.getBoundingClientRect();
            
            // Check if the drop location was successfully inside the boundaries of the queue
            if (e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom) {
                addToQueue(chartDragData.nodeId, chartDragData.name, chartDragData.value, chartDragData.path || chartDragData.name);
            }
        }
        cleanupCustomDrag();
        // Delay resetting the drag state slightly to prevent the chart's native click event from immediately firing
        setTimeout(() => { isDragging = false; }, 50);
    });
}

/**
 * Removes the custom drag ghost element from the DOM and resets drag state variables.
 */
function cleanupCustomDrag() {
    if (dragGhost) {
        dragGhost.remove();
        dragGhost = null;
    }
    chartDragData = null;
    const qc = document.getElementById('queue-container');
    if (qc) qc.classList.remove('bg-gray-800', 'border-red-500/70');
}

/**
 * Updates the ECharts sunburst visualization with new hierarchical data.
 * 
 * @param {Object} data - The node data retrieved from the backend API.
 * @param {boolean} animate - Whether the chart transitions should animate (disabled for rapid updates).
 */
function renderChart(data, animate) {
    const isDark = document.documentElement.classList.contains('dark');
    // Ensure the chart borders match the primary background color for a seamless integration
    const borderColor = isDark ? '#030712' : '#f9fafb';

    const option = {
        backgroundColor: 'transparent',
        color: CHART_COLORS,
        series: {
            type: 'sunburst',
            data: data.chart_data,
            radius: ['35%', '90%'], // Inner radius leaves space for the central donut hole text
            itemStyle: { borderRadius: 4, borderWidth: 2, borderColor: borderColor },
            label: { show: false }, // Text labels are disabled to reduce visual clutter on dense directories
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
