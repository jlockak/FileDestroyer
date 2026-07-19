// ==========================================
// WINDOW MANAGEMENT CONTROLS
// ==========================================

function minimizeWindow() {
    // Check if pywebview is injected (prevents errors if running in a standard browser)
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.minimize();
    }
}

function maximizeWindow() {
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.toggle_maximize();
    }
}

function closeWindow() {
    if (window.pywebview && window.pywebview.api) {
        // Optional: Add a confirmation dialog here if a scan is active!
        window.pywebview.api.close();
    } else {
        // Fallback if testing in a regular web browser
        console.warn("Window close triggered, but pywebview is not active.");
    }
}

// ====== FEATURE: REVEAL IN OS ======
async function revealInOS(path) {
    await fetchAPI('/api/reveal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: path })
    });
}

// ====== FEATURE: LIGHT/DARK MODE ======
function toggleTheme() {
    const html = document.documentElement;
    html.classList.toggle('dark');
    const isDark = html.classList.contains('dark');

    // Save preference
    localStorage.theme = isDark ? 'dark' : 'light';
    updateThemeIcon(isDark);

    // Re-initialize ECharts to match the new theme
    if (myChart) {
        echarts.dispose(document.getElementById('chart-container'));
        initChart();
        if (currentNodeId) loadNode(currentNodeId, false);
    }
}

function updateThemeIcon(isDark) {
    const btn = document.getElementById('theme-toggle');
    if (!btn) return;
    if (isDark) {
        // Sun Icon for Dark Mode (Clicking makes it light)
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"></path></svg>`;
    } else {
        // Moon Icon for Light Mode (Clicking makes it dark)
        btn.innerHTML = `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"></path></svg>`;
    }
}
