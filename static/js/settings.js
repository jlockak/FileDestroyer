// ====== SETTINGS AND UPDATES LOGIC ======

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

function closeSettings() {
    document.getElementById('settings-modal').classList.add('hidden');
}

async function saveSettings() {
    const path = document.getElementById('update-path-input').value;
    const res = await fetchAPI('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ update_path: path })
    });
    if (res && res.success) {
        closeSettings();
        checkUpdate(); // Check for updates after saving new path
    }
}

async function checkUpdate() {
    const res = await fetchAPI('/api/update/check');
    if (res && res.update_available) {
        const banner = document.getElementById('update-banner');
        if (banner) {
            banner.classList.remove('hidden');
            document.getElementById('update-version-text').innerText = `Version ${res.latest_version} is available.`;
        }
    }
}

async function applyUpdate() {
    const overlay = document.getElementById('update-progress-overlay');
    const setIcon = (id, html, classes) => {
        const el = document.getElementById(id);
        if (el) {
            el.innerHTML = html;
            el.className = `flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${classes}`;
        }
    };
    const spinnerHtml = '<i class="fas fa-spinner fa-spin text-sm"></i>';
    const checkHtml = '<i class="fas fa-check text-sm"></i>';
    const activeClass = 'bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400';
    const doneClass = 'bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400';
    const defaultClass = 'bg-gray-200 dark:bg-gray-700 text-gray-500';

    if (overlay) {
        overlay.classList.remove('hidden');
        
        document.getElementById('update-step-downloading').classList.remove('opacity-50');
        document.getElementById('update-step-installing').classList.add('opacity-50');
        document.getElementById('update-step-restarting').classList.add('opacity-50');
        
        setIcon('icon-downloading', spinnerHtml, activeClass);
        setIcon('icon-installing', '<i class="fas fa-box-open text-sm"></i>', defaultClass);
        setIcon('icon-restarting', '<i class="fas fa-sync-alt text-sm"></i>', defaultClass);
        document.getElementById('update-error-container').classList.add('hidden');
    }
    
    await fetchAPI('/api/update/apply', { method: 'POST' });
    
    let retryCount = 0;
    const pollIntervalLocal = setInterval(async () => {
        try {
            const res = await fetchAPI('/api/update/status');
            if (!res) return;
            
            const msgEl = document.getElementById('update-status-message');
            if (msgEl) msgEl.innerText = res.message;
            
            if (res.state === 'error') {
                clearInterval(pollIntervalLocal);
                document.getElementById('update-error-container').classList.remove('hidden');
                document.getElementById('update-error-message').innerText = res.message;
                setIcon('icon-downloading', '<i class="fas fa-times text-sm"></i>', 'bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-400');
                return;
            }
            
            if (res.state === 'downloading') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                setIcon('icon-downloading', spinnerHtml, activeClass);
            } else if (res.state === 'installing') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', spinnerHtml, activeClass);
            } else if (res.state === 'restarting') {
                document.getElementById('update-step-downloading').classList.remove('opacity-50');
                document.getElementById('update-step-installing').classList.remove('opacity-50');
                document.getElementById('update-step-restarting').classList.remove('opacity-50');
                setIcon('icon-downloading', checkHtml, doneClass);
                setIcon('icon-installing', checkHtml, doneClass);
                setIcon('icon-restarting', spinnerHtml, activeClass);
                
                clearInterval(pollIntervalLocal);
                
                // Wait for the restart
                setTimeout(() => {
                    window.location.reload();
                }, 4000);
            }
        } catch (e) {
            // Server might be down during restart, retry reloading
            retryCount++;
            if (retryCount > 3) {
                window.location.reload();
            }
        }
    }, 1000);
}

document.addEventListener('DOMContentLoaded', () => {

    // Check local storage for theme preference
    if (localStorage.theme === 'dark' || (!('theme' in localStorage) && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
        document.documentElement.classList.add('dark');
    } else {
        document.documentElement.classList.remove('dark');
    }
    updateThemeIcon(document.documentElement.classList.contains('dark'));

    initChart();
    initDragAndDrop();

    loadDrives();

    // 2. Chameleon Header Logic (Morphs UI for macOS users)
    const isMac = navigator.userAgent.toLowerCase().includes('mac');
    const header = document.getElementById('app-header');
    const controls = document.getElementById('window-controls');
    const title = document.getElementById('header-title');

    if (isMac && header && controls && title) {
        // Move controls to the far left side of the header
        header.insertBefore(controls, title);

        // Adjust styling so the border separates controls from the title correctly
        controls.classList.remove('ml-4', 'pl-4', 'border-l');
        controls.classList.add('mr-4', 'pr-4', 'border-r');

        // Grab the individual buttons
        const btnMin = document.getElementById('btn-win-min');
        const btnMax = document.getElementById('btn-win-max');
        const btnClose = document.getElementById('btn-win-close');

        // Reorder them to Mac standard: Close -> Minimize -> Maximize
        controls.appendChild(btnClose);
        controls.appendChild(btnMin);
        controls.appendChild(btnMax);

        // Restyle them into Mac "Traffic Lights"
        const macBtnBaseClass = "w-3 h-3 rounded-full flex items-center justify-center text-transparent hover:text-black/60 transition-colors shadow-inner";

        btnClose.className = `${macBtnBaseClass} bg-[#ff5f56] hover:bg-[#ff5f56]`;
        btnMin.className   = `${macBtnBaseClass} bg-[#ffbd2e] hover:bg-[#ffbd2e]`;
        btnMax.className   = `${macBtnBaseClass} bg-[#27c93f] hover:bg-[#27c93f]`;

        // Update SVGs to be tiny inner-icons for the traffic lights
        btnClose.innerHTML = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M6 18L18 6M6 6l12 12"></path></svg>`;
        btnMin.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="4" d="M20 12H4"></path></svg>`;
        btnMax.innerHTML   = `<svg class="w-2 h-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M12 4v16m8-8H4"></path></svg>`;
    }
});
