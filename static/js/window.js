// ==========================================
// WINDOW MANAGEMENT CONTROLS
// ==========================================

/**
 * Minimizes the application window to the taskbar/dock.
 * Relies on the PyWebView API bridge. Fails gracefully if running in a standard browser.
 */
function minimizeWindow() {
    // Check if pywebview is injected (prevents errors if testing the UI in a standard browser)
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.minimize();
    }
}

/**
 * Toggles the maximized state of the application window.
 */
function maximizeWindow() {
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.toggle_maximize();
    }
}

/**
 * Terminates the application and closes the main window.
 */
function closeWindow() {
    if (window.pywebview && window.pywebview.api) {
        // Optional: Could add a confirmation dialog here if a heavy disk scan is active
        window.pywebview.api.close();
    } else {
        // Fallback logging for browser-based testing
        console.warn("Window close triggered, but pywebview is not active.");
    }
}

/**
 * Commands the operating system to open the native file explorer (Finder, Windows Explorer)
 * and highlight the specified path.
 * 
 * @param {string} path - The absolute file path to reveal in the OS.
 */
async function revealInOS(path) {
    await fetchAPI('/api/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: path })
    });
}

/**
 * Toggles the application between Light Mode and Dark Mode.
 * Persists the user's preference in LocalStorage and dynamically updates the ECharts color scheme.
 */
function toggleTheme() {
    const html = document.documentElement;
    html.classList.toggle('dark');
    const isDark = html.classList.contains('dark');

    // Save preference for future sessions
    localStorage.theme = isDark ? 'dark' : 'light';
    updateThemeIcon(isDark);

    // ECharts instances cannot be re-themed on the fly natively. 
    // They must be completely destroyed and re-initialized with the new theme string.
    if (myChart) {
        echarts.dispose(document.getElementById('chart-container'));
        initChart();
        
        // Re-render the current node data into the new chart instance without animations
        if (currentNodeId) loadNode(currentNodeId, false);
    }
}

/**
 * Swaps the SVG icon inside the theme toggle button (Sun for Dark Mode, Moon for Light Mode).
 * 
 * @param {boolean} isDark - Whether the application is currently in dark mode.
 */
function updateThemeIcon(isDark) {
    const btn = document.getElementById('theme-toggle');
    if (!btn) return;
    if (isDark) {
        // Render a Sun Icon to indicate that clicking will switch to Light Mode
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path></svg>`;
    } else {
        // Render a Moon Icon to indicate that clicking will switch to Dark Mode
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path></svg>`;
    }
}

// Show native window controls and enable drag cursor only if pywebview is available
window.addEventListener('pywebviewready', function() {
    document.getElementById('btn-win-min').classList.remove('hidden');
    document.getElementById('btn-win-max').classList.remove('hidden');
    document.getElementById('btn-win-close').classList.remove('hidden');
    document.getElementById('app-header').classList.add('cursor-move');
});
