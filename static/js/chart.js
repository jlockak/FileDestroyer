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
                    const tpl = document.getElementById('tpl-drag-ghost');
                    dragGhost = tpl.content.cloneNode(true).firstElementChild;
                    dragGhost.querySelector('.ghost-text').textContent = `Queue: ${chartDragData.name}`;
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
