# File Destroyer

File Destroyer is a modern, cross-platform disk visualization and cleanup utility designed for airgapped or offline environments. It analyzes file systems, detects duplicate files, and provides a stunning ECharts-powered sunburst visualization of disk usage.

## Architecture

File Destroyer operates on a decoupled architecture, bridging a beautiful HTML/JS/CSS frontend with a robust Python backend via PyWebView. 

```mermaid
graph TD
    UI[Frontend UI<br/>HTML/JS/ECharts] <-->|REST API / JSON| Flask[Flask Web Server<br/>web_app_api_handler.py]
    
    Flask --> Scanner[Disk Scanner<br/>disk_scanner.py]
    Flask --> Dupes[Duplicate Finder<br/>duplicate_finder.py]
    Flask --> Updater[Update Manager<br/>update_manager.py]
    
    Scanner --> OS[OS Abstraction Layer<br/>os_utils.py]
    Updater --> OS
    Flask --> OS
    
    OS --> Win32[Windows OS]
    OS --> macOS[macOS]
    OS --> Linux[Linux]
    
    PyWebView[PyWebView / main.py] -.->|Hosts & Renders| UI
```

### Core Components
- **`main.py`**: The application entry point. Initializes the Werkzeug background thread, hooks up PyWebView, and manages graceful shutdowns.
- **`web_app_api_handler.py`**: The Flask application that routes REST API calls and serves static assets.
- **`os_utils.py`**: A cross-platform abstraction layer that handles file exploration, dialog pickers, and OS-specific scripts, completely decoupling business logic from `sys.platform`.
- **`update_manager.py`**: A dedicated orchestrator for the complex, multi-stage self-update process (downloading zips, extracting, batch scripting, and restarting).
- **`disk_scanner.py`**: An incredibly fast, multi-threaded disk crawler.
- **`duplicate_finder.py`**: Background engine that calculates secure cryptographic hashes (MD5/SHA256 fallback) to detect duplicate files across the system.

## Developer Setup

This project uses `uv` for lightning-fast dependency management.

1. Ensure you have `uv` installed (`pip install uv`).
2. Clone the repository and navigate into the root directory.
3. Sync dependencies:
   ```bash
   uv sync
   ```
4. Run the application in development mode:
   ```bash
   uv run python main.py
   ```

### Logging
During development, logs are output directly to standard output. 
In production, logs are securely rotated at 5MB and stored in:
- **Windows**: `%APPDATA%\FileDestroyer\app.log`

## Deployment & Packaging

File Destroyer leverages `PyInstaller` to bundle the entire Python runtime, dependencies, and static frontend assets into a single portable executable.

### 1. Build the Executable

**Windows** (Run from a Windows machine or VM):
```bash
uv run pyinstaller --name "File Destroyer" --noconsole --onefile --icon="static/images/icon.ico" --add-data "static:static" main.py
```
*Note: This generates `dist\File Destroyer.exe`.*

**macOS** (Run from a Mac):
```bash
uv run pyinstaller --name "File Destroyer" --windowed --icon="static/images/icon.icns" --add-data "static:static" main.py
```
*Note: This generates a standard `.app` bundle in the `dist/` folder.*

### 2. Create the Installer (Windows Only)

We use **Inno Setup** to create a professional installation wizard (`.exe`).

1. Download and install [Inno Setup 6+](https://jrsoftware.org/isinfo.php).
2. Open the `installer.iss` file located in the root of the repository.
3. Click the **Compile** button in the Inno Setup IDE.
4. The final, distributable installer will be generated in the `installer_output` folder.

This installer includes proper Desktop shortcuts, Start Menu registry entries, and an uninstaller.