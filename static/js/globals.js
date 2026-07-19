let myChart = null;
let isScanning = false;
let pollInterval = null;
let dupePollInterval = null;

let currentNodeId = null;
let parentNodeId = null;
let deleteQueue = new Map();

// Custom variables for ECharts Drag & Drop integration
let chartDragData = null;
let dragGhost = null;
let startX = 0, startY = 0;
let isDragging = false;

// Build the Premium "Dracula" palette dynamically from Tailwind Config
const dColors = tailwind.config.theme.extend.colors.dracula;
const CHART_COLORS = [
    dColors.pink,
    dColors.purple,
    dColors.cyan,
    dColors.green,
    dColors.yellow,
    dColors.orange,
    dColors.red,
    dColors.blue
];

async function fetchAPI(endpoint, options = {}) {
    try {
        const res = await fetch(endpoint, options);
        if (!res.ok) return null;
        return await res.json();
    } catch (err) {
        console.error("API Error:", err);
        return null;
    }
}

function formatBytes(bytes) {
    if (!+bytes) return '0 B';
    const k = 1000;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
}

// ====== FEATURE 6: SYSTEM FOLDER WARNING ======
function isSystemFolder(path) {
    if (!path) return false;
    if (path === ":::SYSTEM_SPACE:::") return true; // Block our custom inaccessible space

    const p = path.toLowerCase().replace(/\\/g, '/');
    // Matches root system directories natively across Windows and Unix
    const sysRegex = /^([a-z]:)?\/(windows|program files|system|library|bin|sbin|usr)/;
    return sysRegex.test(p);
}
