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

File Destroyer is distributed as a bundled Python environment (using `.venv`) wrapped by a native C# launcher, bypassing the need for slow extracting bundlers like PyInstaller.

### 1. Build the Native Launcher

We use a small C# wrapper (`FileDestroyer.exe`) that silently launches the background Python process without displaying a console window.
1. Ensure your Python environment is set up.
2. Run `python build_launcher.py`.
3. This compiles `launcher.cs` into `FileDestroyer.exe` using the standard `.NET` compiler included in Windows (`csc.exe`).

### 2. Create the Installer (Windows Only)

You have two pathways to create the final distributable installer:

#### Pathway A: Custom Native C# Setup (Recommended for Corporate/Airgapped)
This pathway uses a custom-built, 100% native C# installer that requires zero external dependencies (no InnoSetup required). It packages the entire application into a `.zip` and embeds it directly into the setup executable.
1. Ensure `FileDestroyer.exe` has been built via `build_launcher.py`.
2. Run `python build_csharp_installer.py`.
3. The script will bundle the `.venv`, static assets, and source code into a `payload.zip`.
4. It will then compile the setup wizard UI, embedding the `.zip` as a resource.
5. The final distributable installer will be output to `installer_output\FileDestroyer_Native_Setup.exe`.

#### Pathway B: Inno Setup
If you are in an environment that permits third-party installer software, you can use the traditional Inno Setup pathway.
1. Download and install [Inno Setup 7+](https://jrsoftware.org/isinfo.php).
2. Ensure `FileDestroyer.exe` has been built via `build_launcher.py`.
3. Open the `installer.iss` file located in the root of the repository.
4. Click the **Compile** button in the Inno Setup IDE.
5. The installer will be generated in the `installer_output` folder.

Both installers include proper Desktop shortcuts, Start Menu registry entries, and an uninstaller.