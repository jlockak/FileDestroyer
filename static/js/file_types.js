// --- File Types Chart Logic ---

let fileTypesChartInstance = null;

function openFileTypesModal() {
    document.getElementById('file-types-modal').classList.remove('hidden');
    renderFileTypesChart();
}

function closeFileTypesModal() {
    document.getElementById('file-types-modal').classList.add('hidden');
}

function renderFileTypesChart() {
    if (!latestCategories) return;

    const container = document.getElementById('file-types-chart-container');
    if (!fileTypesChartInstance) {
        fileTypesChartInstance = echarts.init(container);
    }

    const categories = Object.keys(latestCategories);
    const data = Object.values(latestCategories);

    const isDark = document.documentElement.classList.contains('dark');
    const textColor = isDark ? '#9CA3AF' : '#4B5563';
    
    // Sort data for better visualization
    const sortedData = categories.map((name, idx) => ({ name, value: data[idx] }))
        .sort((a, b) => b.value - a.value);

    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: function (params) {
                const param = params[0];
                return `${param.name}: ${formatBytes(param.value)}`;
            }
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            data: sortedData.map(item => item.name),
            axisLabel: { color: textColor },
            axisLine: { lineStyle: { color: isDark ? '#374151' : '#D1D5DB' } }
        },
        yAxis: {
            type: 'value',
            axisLabel: {
                color: textColor,
                formatter: (value) => formatBytes(value)
            },
            splitLine: { lineStyle: { color: isDark ? '#1F2937' : '#F3F4F6' } }
        },
        series: [
            {
                name: 'Size',
                type: 'bar',
                data: sortedData.map(item => item.value),
                itemStyle: {
                    color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                        { offset: 0, color: dColors.purple },
                        { offset: 1, color: dColors.blue }
                    ]),
                    borderRadius: [4, 4, 0, 0]
                }
            }
        ]
    };

    fileTypesChartInstance.setOption(option);
}

// Handle window resize for the file types chart
window.addEventListener('resize', () => {
    if (fileTypesChartInstance) {
        fileTypesChartInstance.resize();
    }
});
