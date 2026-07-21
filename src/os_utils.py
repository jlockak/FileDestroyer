"""
Cross-platform OS abstraction layer.
Handles filesystem revealing, dialogs, and platform-specific update mechanics.
"""

import sys
import os
import shutil
import string
import subprocess
import logging

logger = logging.getLogger(__name__)

def is_windows() -> bool:
    """Returns True if running on Windows."""
    return sys.platform == "win32"

def is_macos() -> bool:
    """Returns True if running on macOS."""
    return sys.platform == "darwin"

def is_linux() -> bool:
    """Returns True if running on Linux."""
    return sys.platform.startswith("linux")

def _launch_detached(cmd, **kwargs):
    """Helper to launch detached processes without triggering pylint context manager warnings."""
    return subprocess.Popen(cmd, **kwargs)

def _get_windows_drives() -> list[dict]:
    drives = []
    for letter in string.ascii_uppercase:
        path = f"{letter}:\\"
        if os.path.exists(path):
            try:
                usage = shutil.disk_usage(path)
                if usage.total > 0:
                    drives.append({
                        "name": f"Local Disk ({letter}:)",
                        "path": path,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                        "is_favorite": False,
                    })
            except OSError:
                pass
    return drives

def _get_macos_drives() -> list[dict]:
    drives = []
    try:
        usage = shutil.disk_usage("/")
        drives.append({
            "name": "Macintosh HD", "path": "/",
            "total": usage.total, "used": usage.used, "free": usage.free,
            "is_favorite": False,
        })
        if os.path.exists("/Volumes"):
            for vol in os.listdir("/Volumes"):
                path = os.path.join("/Volumes", vol)
                if os.path.ismount(path):
                    try:
                        usage = shutil.disk_usage(path)
                        drives.append({
                            "name": vol, "path": path,
                            "total": usage.total, "used": usage.used, "free": usage.free,
                            "is_favorite": False,
                        })
                    except OSError:
                        pass
    except OSError:
        pass
    return drives

def _get_linux_drives() -> list[dict]:
    drives = []
    try:
        usage = shutil.disk_usage("/")
        drives.append({
            "name": "Root File System", "path": "/",
            "total": usage.total, "used": usage.used, "free": usage.free,
            "is_favorite": False,
        })
    except OSError:
        pass
    return drives

def get_drives() -> list[dict]:
    """Retrieves all attached physical drives in a cross-platform manner."""
    if is_windows():
        return _get_windows_drives()
    if is_macos():
        return _get_macos_drives()
    return _get_linux_drives()

def reveal_file_in_explorer(path: str):
    """Opens the native file explorer and highlights the target file."""
    if not path or not os.path.exists(path):
        return

    try:
        if is_windows():
            subprocess.run(["explorer", "/select,", os.path.normpath(path)], check=False)
        elif is_macos():
            subprocess.run(["open", "-R", path], check=False)
        else:
            subprocess.run(["xdg-open", os.path.dirname(path)], check=False)
    except OSError as e:
        logger.error("Failed to reveal file: %s", e)

def get_native_directory_picker() -> str | None:
    """Spawns a native OS directory picker dialog, bypassing pywebview restrictions."""
    try:
        if is_macos():
            script = 'tell application "System Events" to return POSIX path of (choose folder)'
            result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, check=True)
            path = result.stdout.strip()
            if path:
                return path
        else:
            script = (
                "import tkinter as tk; "
                "from tkinter import filedialog as fd; "
                "root=tk.Tk(); "
                "root.attributes('-topmost', True); "
                "root.withdraw(); "
                "print(fd.askdirectory()); "
                "root.destroy()"
            )
            creationflags = 0x08000000 if is_windows() else 0
            result = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                creationflags=creationflags,
                check=False
            )
            path = result.stdout.strip()
            if path and path != "()":
                return path
    except OSError as e:
        logger.error("Error launching directory picker: %s", e)
    return None

def apply_installer_update(dest_file: str, temp_dir: str, upath: str):
    """Applies an installer based update, handling OS-specific script generation."""
    current_exe = sys.executable
    exe_basename = os.path.basename(current_exe)

    if is_windows():
        if getattr(sys, "frozen", False):
            launch_cmd = f'explorer.exe "{current_exe}"'
        else:
            main_script = os.path.abspath(sys.argv[0])
            launch_cmd = f'start "" "{current_exe}" "{main_script}"'

        bat_path = os.path.join(temp_dir, "update_installer.bat")
        bat_content = f"""@echo off
timeout /t 2 /nobreak > NUL
taskkill /IM "{exe_basename}" /F > NUL 2>&1
start /wait "" "{dest_file}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /UPDATEPATH="{upath}"
{launch_cmd}
del "%~f0"
"""
        with open(bat_path, "w", encoding="utf-8") as bat_file:
            bat_file.write(bat_content)

        logger.info("Running installer update batch script: %s", bat_path)
        _launch_detached(["cmd.exe", "/c", bat_path], creationflags=0x08000000)
    else:
        # Mac/Linux best effort script
        is_froz = getattr(sys, "frozen", False)
        launch_cmd = f'"{current_exe}"' if is_froz else f'"{current_exe}" "{os.path.abspath(sys.argv[0])}"'
        sh_path = os.path.join(temp_dir, "update_installer.sh")
        sh_content = f"""#!/bin/bash
sleep 2
pkill -f "{exe_basename}"
chmod +x "{dest_file}"
"{dest_file}"
{launch_cmd} &
rm -- "$0"
"""
        with open(sh_path, "w", encoding="utf-8") as sh_file:
            sh_file.write(sh_content)
        os.chmod(sh_path, 0o755)
        logger.info("Running installer update shell script: %s", sh_path)
        _launch_detached(["bash", sh_path], start_new_session=True)
    os._exit(0)

def apply_zip_major_update(dest_file: str, temp_dir: str):
    """Applies a major zip update, shutting down the app, extracting over the install dir, and restarting."""
    current_exe = sys.executable
    exe_basename = os.path.basename(current_exe)
    is_froz = getattr(sys, "frozen", False)
    if is_froz:
        install_dir = os.path.dirname(current_exe)
    else:
        install_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    if is_windows():
        if is_froz:
            launch_cmd = f'start "" "{current_exe}"'
        else:
            main_script = os.path.join(install_dir, "main.py")
            launch_cmd = f'start "" "{current_exe}" "{main_script}"'

        bat_path = os.path.join(temp_dir, "update_zip_major.bat")
        # Use Windows 10+ native tar.exe to extract the zip file quickly and force overwrite
        bat_content = f"""@echo off
timeout /t 2 /nobreak > NUL
taskkill /IM "{exe_basename}" /F > NUL 2>&1
tar.exe -xf "{dest_file}" -C "{install_dir}"
{launch_cmd}
del "%~f0"
"""
        with open(bat_path, "w", encoding="utf-8") as bat_file:
            bat_file.write(bat_content)

        logger.info("Running zip major update batch script: %s", bat_path)
        _launch_detached(["cmd.exe", "/c", bat_path], creationflags=0x08000000)
    else:
        # Mac/Linux best effort script
        launch_cmd = f'"{current_exe}"' if is_froz else f'"{current_exe}" "{main_script}"'
        sh_path = os.path.join(temp_dir, "update_zip_major.sh")
        sh_content = f"""#!/bin/bash
sleep 2
pkill -f "{exe_basename}"
unzip -o "{dest_file}" -d "{install_dir}"
{launch_cmd} &
rm -- "$0"
"""
        with open(sh_path, "w", encoding="utf-8") as sh_file:
            sh_file.write(sh_content)
        os.chmod(sh_path, 0o755)
        logger.info("Running zip major update shell script: %s", sh_path)
        _launch_detached(["bash", sh_path], start_new_session=True)
    os._exit(0)
