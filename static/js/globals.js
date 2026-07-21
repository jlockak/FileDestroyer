/**
 * Global instance of the ECharts object for the sunburst chart.
 * @type {echarts.ECharts|null}
 */
let myChart = null;

/**
 * Indicates whether a disk scan is currently in progress.
 * @type {boolean}
 */
let isScanning = false;

/**
 * Interval ID for polling the backend scan status.
 * @type {number|null}
 */
let pollInterval = null;

/**
 * Interval ID for polling the duplicate finder algorithm status.
 * @type {number|null}
 */
let dupePollInterval = null;

/**
 * Stores the latest file category data from the scan.
 * @type {Object|null}
 */
let latestCategories = null;

/**
 * Interval ID for polling empty directories status.
 * @type {number|null}
 */
let emptyDirsPollInterval = null;

/**
 * The unique identifier of the directory node currently being viewed.
 * @type {string|null}
 */
let currentNodeId = null;

/**
 * The unique identifier of the parent directory node of the current view.
 * @type {string|null}
 */
let parentNodeId = null;

/**
 * Map tracking files and folders queued for deletion.
 * Keys are node IDs, values are objects containing { name, size, path }.
 * @type {Map<string, Object>}
 */
let deleteQueue = new Map();

// --- ECharts Drag & Drop Variables ---

/**
 * Temporarily stores the data of the chart segment currently being dragged.
 * @type {Object|null}
 */
let chartDragData = null;

/**
 * DOM element representing the floating label during a drag operation.
 * @type {HTMLElement|null}
 */
let dragGhost = null;

/**
 * Starting X coordinate of the mouse drag.
 * @type {number}
 */
let startX = 0;

/**
 * Starting Y coordinate of the mouse drag.
 * @type {number}
 */
let startY = 0;

/**
 * Indicates whether a drag operation is actively occurring on the chart.
 * @type {boolean}
 */
let isDragging = false;

/**
 * Extracts the 'Dracula' theme colors dynamically from the loaded Tailwind configuration.
 * @type {Object}
 */
const dColors = tailwind.config.theme.extend.colors.dracula;

/**
 * Array of predefined colors used to style the segments in the ECharts sunburst visualization.
 * @type {string[]}
 */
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

/**
 * Wrapper for standard fetch operations to handle HTTP errors and JSON parsing.
 * 
 * @param {string} endpoint - The API endpoint to fetch.
 * @param {Object} [options={}] - Additional fetch options (method, headers, body, etc.).
 * @returns {Promise<Object|null>} A promise resolving to the JSON response, or null if it fails.
 */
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

/**
 * Converts a raw byte count into a human-readable string (e.g., KB, MB, GB).
 * 
 * @param {number} bytes - The number of bytes to format.
 * @returns {string} The formatted string with appropriate units.
 */
function formatBytes(bytes) {
    if (!+bytes) return '0 B';
    const k = 1000;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${parseFloat((bytes / Math.pow(k, i)).toFixed(2))} ${sizes[i]}`;
}

/**
 * Determines whether a given file path belongs to a protected operating system directory.
 * This acts as a safety guard to prevent accidental deletion of critical system files.
 * 
 * @param {string} path - The absolute file path to check.
 * @returns {boolean} True if the folder is considered a protected system directory, false otherwise.
 */
function isSystemFolder(path) {
    if (!path) return false;
    if (path === ":::SYSTEM_SPACE:::") return true; // Block our custom inaccessible space

    const p = path.toLowerCase().replace(/\\/g, '/');
    // Matches root system directories natively across Windows and Unix
    const sysRegex = /^([a-z]:)?\/(windows|program files|system|library|bin|sbin|usr)/;
    return sysRegex.test(p);
}

// Start heartbeat ping for fallback browser mode
setInterval(() => {
    if (!window.pywebview) {
        fetchAPI('/api/heartbeat', { method: 'POST' });
    }
}, 3000);

// Disable native browser context menus unless the target is an input field
document.addEventListener('contextmenu', event => {
    if (event.target.tagName !== 'INPUT' && event.target.tagName !== 'TEXTAREA') {
        event.preventDefault();
    }
});

// Disable common browser keyboard shortcuts (F5, Ctrl+R, etc.)
document.addEventListener('keydown', event => {
    // Allow F12 (DevTools) for debugging
    if (event.key === 'F12') return;

    if (
        event.key === 'F5' ||
        (event.ctrlKey && event.key === 'r') ||
        (event.ctrlKey && event.key === 'R') ||
        (event.metaKey && event.key === 'r') ||
        (event.metaKey && event.key === 'R') ||
        (event.ctrlKey && event.key === 'p') || // print
        (event.metaKey && event.key === 'p')
    ) {
        event.preventDefault();
    }
});
