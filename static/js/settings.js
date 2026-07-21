// ====== SETTINGS AND UPDATES LOGIC ======

/**
 * Fetches the current application settings and displays the Settings configuration modal.
 */
async function openSettings() {
    const res = await fetchAPI('/api/settings');
    if (res) {
        document.getElementById('update-path-input').value = res.update_path || "";
        const versionEl = document.getElementById('settings-app-version');
        if (versionEl && res.version) {
            versionEl.innerText = `v${res.version}`;
        }
    }
    document.getElementById('settings-modal').classList.remove('hidden');
}

/**
 * Closes the Settings configuration modal.
 */
function closeSettings() {
    document.getElementById('settings-modal').classList.add('hidden');
}

/**
 * Persists the configured application settings back to the Python backend.
 * Triggers a silent update check immediately after saving to see if new settings 
 * discover an available update.
 */
async function saveSettings() {
    const path = document.getElementById('update-path-input').value;
    const res = await fetchAPI('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ update_path: path })
    });
    
    if (res && res.success) {
        closeSettings();
        checkUpdate(); // Check for updates after saving a new update directory path
    }
}

/**
 * Checks the backend to see if a newer version of the application is available.
 * Displays an update notification banner at the top of the UI if true.
 */
async function checkUpdate() {
    const res = await fetchAPI('/api/update/check');
    if (res && res.update_available) {
        const banner = document.getElementById('update-banner');
        if (banner) {
            banner.classList.remove('hidden');
            let msg = `Version ${res.latest_version} is available.`;
            if (res.update_type === 'zip') {
                msg = `Version ${res.latest_version} Available (Live Update)`;
            } else if (res.update_type === 'installer') {
                msg = `Version ${res.latest_version} Available (Restart Required)`;
            }
            document.getElementById('update-version-text').innerText = msg;
        }
    }
    return res;
}

/**
 * Manually checks for updates from the UI.
 */
async function checkForUpdatesNow() {
    const btn = document.getElementById('btn-check-updates');
    const icon = document.getElementById('icon-check-updates');
    if (btn) btn.disabled = true;
    if (icon) icon.classList.add('fa-spin');
    
    try {
        const res = await checkUpdate();
        if (res && !res.update_available) {
            const statusEl = document.getElementById('settings-latest-status');
            if (statusEl) {
                statusEl.classList.remove('hidden');
                setTimeout(() => {
                    statusEl.classList.add('hidden');
                }, 3000);
            }
        } else if (res && res.update_available) {
            closeSettings();
        }
    } finally {
        setTimeout(() => {
            if (btn) btn.disabled = false;
            if (icon) icon.classList.remove('fa-spin');
        }, 500);
    }
}

/**
 * Initiates the auto-update process.
 * Replaces the UI with an un-dismissible progress overlay to prevent interference,
 * and polls the backend during the download, install, and restart phases.
 */
async function applyUpdate() {
    const overlay = document.getElementById('update-progress-overlay');
    
    // Helper function to dynamically swap status icons in the update modal
    const setIcon = (id, html, classes) => {
        const el = document.getElementById(id);
        if (el) {
            el.innerHTML = html;
            el.className = `flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${classes}`;
        }
    };
    
    // Standardized icon markup
    const spinnerHtml = '<i class="fas fa-spinner fa-spin text-sm"></i>';
    const checkHtml = '<i class="fas fa-check text-sm"></i>';
    const activeClass = 'bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400';
    const doneClass = 'bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400';
    const defaultClass = 'bg-gray-200 dark:bg-gray-700 text-gray-500';

    if (overlay) {
        overlay.classList.remove('hidden');
        
        // Reset the UI progress steps
        document.getElementById('update-step-downloading').classList.remove('opacity-50');
        document.getElementById('update-step-installing').classList.add('opacity-50');
        document.getElementById('update-step-restarting').classList.add('opacity-50');
        
        setIcon('icon-downloading', spinnerHtml, activeClass);
        setIcon('icon-installing', '<i class="fas fa-box-open text-sm"></i>', defaultClass);
        setIcon('icon-restarting', '<i class="fas fa-sync-alt text-sm"></i>', defaultClass);
        document.getElementById('update-error-container').classList.add('hidden');
    }
    
    // Trigger the update execution
    await fetchAPI('/api/update/apply', { method: 'POST' });
    
    let retryCount = 0;
    const pollIntervalLocal = setInterval(async () => {
        try {
            const res = await fetchAPI('/api/update/status');
            if (!res) return;
            
            const msgEl = document.getElementById('update-status-message');
            if (msgEl) msgEl.innerText = res.message;
            
            // Handle fatal update errors
            if (res.state === 'error') {
                clearInterval(pollIntervalLocal);
                document.getElementById('update-error-container').classList.remove('hidden');
                document.getElementById('update-error-message').innerText = res.message;
                setIcon('icon-downloading', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                return;
            }
            
            // Step 1: Downloading
            if (res.state === 'downloading') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                setIcon('icon-downloading', spinnerHtml, activeClass);
                
            // Step 2: Installing
            } else if (res.state === 'installing') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', spinnerHtml, activeClass);
                
            // Step 3: Restarting Core Application
            } else if (res.state === 'restarting') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                document.getElementById('update-step-restarting').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', checkHtml, doneClass);
                setIcon('icon-restarting', spinnerHtml, activeClass);
                
                clearInterval(pollIntervalLocal);
                
                // Wait briefly for the backend process to terminate and restart, then force a hard reload
                setTimeout(() => {
                    window.location.reload();
                }, 4000);
                
            // Step 4: Live Update
            } else if (res.state === 'ready_for_live_update') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                document.getElementById('update-step-restarting').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', checkHtml, doneClass);
                setIcon('icon-restarting', spinnerHtml, activeClass);
                
                clearInterval(pollIntervalLocal);
                
                if (window.pywebview && window.pywebview.api) {
                    try {
                        const result = await window.pywebview.api.apply_live_update(res.dest_file);
                        if (result && result.success) {
                            setTimeout(() => {
                                window.location.reload(true);
                            }, 500);
                        } else {
                            // Show the explicit python error in the UI
                            document.getElementById('update-error-container').classList.remove('hidden');
                            document.getElementById('update-error-message').innerText = result ? result.error : "Unknown error in apply_live_update";
                            setIcon('icon-restarting', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                        }
                    } catch (err) {
                        document.getElementById('update-error-container').classList.remove('hidden');
                        document.getElementById('update-error-message').innerText = "Bridge Error: " + err;
                        setIcon('icon-restarting', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                    }
                } else {
                    // Fallback for normal web browser
                    try {
                        const result = await fetchAPI('/api/update/fallback_live_update', { method: 'POST' });
                        if (result && result.success) {
                            // The backend is restarting, so we need to wait a little bit longer
                            setTimeout(() => {
                                window.location.reload(true);
                            }, 3000);
                        } else {
                            document.getElementById('update-error-container').classList.remove('hidden');
                            document.getElementById('update-error-message').innerText = result ? result.error : "Unknown error in fallback update";
                            setIcon('icon-restarting', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                        }
                    } catch (err) {
                        // The server might have died immediately after extracting, wait and retry reload
                        setTimeout(() => {
                            window.location.reload(true);
                        }, 4000);
                    }
                }
            }
        } catch (e) {
            // The server might temporarily drop requests while it is aggressively restarting itself.
            // We implement a basic retry mechanism before assuming the application has died.
            retryCount++;
            if (retryCount > 3) {
                window.location.reload();
            }
        }
    }, 1000);
}

// ==========================================
// APPLICATION INITIALIZATION (BOOTSTRAP)
// ==========================================

/**
 * Primary initialization hook. Fires once the DOM is fully constructed.
 * Bootstraps the UI, initializes external libraries, and queries initial state.
 */
document.addEventListener('DOMContentLoaded', () => {

    // 1. Resolve and apply the user's Theme Preference (Dark/Light)
    if (localStorage.theme === 'dark' || (!('theme' in localStorage) && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
        document.documentElement.classList.add('dark');
    } else {
        document.documentElement.classList.remove('dark');
    }
    updateThemeIcon(document.documentElement.classList.contains('dark'));

    // 2. Initialize Core Components
    initChart();
    initDragAndDrop();
    loadDrives(); // Fetch initial dashboard statistics
    checkUpdate(); // Check for available updates on boot
    
    // Set up a recurring heartbeat to check for updates every 5 minutes
    setInterval(checkUpdate, 5 * 60 * 1000);

    // 3. Platform-Specific UI Morphing (macOS Chameleon Headers)
    const isMac = navigator.userAgent.toLowerCase().includes('mac');
    const header = document.getElementById('app-header');
    const controls = document.getElementById('window-controls');
    const title = document.getElementById('header-title');

    // If running on macOS, we restructure the custom window controls to emulate 
    // native macOS "Traffic Lights" positioned on the left side of the title bar.
    if (isMac && header && controls && title) {
        
        // Relocate controls to the far left of the header
        header.insertBefore(controls, title);

        // Adjust border styling to separate controls from the title correctly
        controls.classList.remove('ml-4', 'pl-4', 'border-l');
        controls.classList.add('mr-4', 'pr-4', 'border-r');

        // Extract individual window action buttons
        const btnMin = document.getElementById('btn-win-min');
        const btnMax = document.getElementById('btn-win-max');
        const btnClose = document.getElementById('btn-win-close');

        // Reorder buttons to match standard macOS convention: Close -> Minimize -> Maximize
        controls.appendChild(btnClose);
        controls.appendChild(btnMin);
        controls.appendChild(btnMax);

        // Apply native macOS color palette and styling to the buttons
        const macBtnBaseClass = "w-3 h-3 rounded-full flex items-center justify-center text-transparent hover:text-black/60 transition-colors shadow-inner";
        btnClose.className = `${macBtnBaseClass} bg-[#ff5f56] hover:bg-[#ff5f56]`;
        btnMin.className   = `${macBtnBaseClass} bg-[#ffbd2e] hover:bg-[#ffbd2e]`;
        btnMax.className   = `${macBtnBaseClass} bg-[#27c93f] hover:bg-[#27c93f]`;

        // Inject subtle, hover-only SVGs to mimic native macOS traffic light iconography
        btnClose.innerHTML = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M6 18L18 6M6 6l12 12"></path></svg>`;
        btnMin.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="4" d="M20 12H4"></path></svg>`;
        btnMax.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M12 4v16m8-8H4"></path></svg>`;
    }
});
