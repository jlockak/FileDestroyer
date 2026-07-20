"""
Build script for the Custom Native C# Setup Installer.

This script automates the creation of a zero-dependency Native Windows Installer.
It compresses the application payload, dynamically generates a C# WinForms installer UI,
embeds the payload as a compiled resource, and invokes `csc.exe` to produce the final `.exe`.
The generated installer natively extracts the payload via PowerShell and creates shortcuts.
"""

import os
import subprocess
import shutil

cs_code = r"""
using System;
using System.IO;
using System.Windows.Forms;
using System.Drawing;
using System.Reflection;
using System.Threading;
using System.Diagnostics;
using Microsoft.Win32;

[assembly: AssemblyTitle("File Destroyer Setup")]
[assembly: AssemblyProduct("File Destroyer Setup")]
[assembly: AssemblyDescription("Native Installer for File Destroyer")]
[assembly: AssemblyCompany("Jeremy Laughlin")]
[assembly: AssemblyFileVersion("1.1.24.0")]

namespace Installer {
    public class InstallerForm : Form {
        private ProgressBar progressBar;
        private Label statusLabel;
        
        public InstallerForm() {
            try {
                this.Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("AppIcon"));
            } catch { }
            
            Label title = new Label();
            title.Text = "File Destroyer Installation";
            title.Font = new Font("Segoe UI", 14, FontStyle.Bold);
            title.Location = new Point(20, 10);
            title.Size = new Size(340, 30);
            this.Controls.Add(title);

            this.Text = "File Destroyer Setup";
            this.Size = new Size(400, 150);
            this.StartPosition = FormStartPosition.CenterScreen;
            this.FormBorderStyle = FormBorderStyle.FixedDialog;
            this.MaximizeBox = false;
            this.MinimizeBox = false;
            
            statusLabel = new Label();
            statusLabel.Text = "Initializing...";
            statusLabel.Location = new Point(20, 45);
            statusLabel.Size = new Size(340, 20);
            this.Controls.Add(statusLabel);
            
            progressBar = new ProgressBar();
            progressBar.Style = ProgressBarStyle.Marquee;
            progressBar.Location = new Point(20, 70);
            progressBar.Size = new Size(340, 30);
            this.Controls.Add(progressBar);
            
            this.Shown += new EventHandler(Form_Shown);
        }
        
        private void Form_Shown(object sender, EventArgs e) {
            Thread thread = new Thread(new ThreadStart(InstallProcess));
            thread.Start();
        }
        
        private void UpdateStatus(string text) {
            if (this.InvokeRequired) {
                this.Invoke(new Action(() => UpdateStatus(text)));
                return;
            }
            statusLabel.Text = text;
        }
        
        private void InstallProcess() {
            try {
                string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                string installDir = Path.Combine(localAppData, "Programs", "File Destroyer");
                
                UpdateStatus("Preparing installation directory...");
                if (!Directory.Exists(installDir)) {
                    Directory.CreateDirectory(installDir);
                }
                
                UpdateStatus("Extracting files...");
                string tempZip = Path.Combine(Path.GetTempPath(), "payload_" + Guid.NewGuid().ToString() + ".zip");
                
                using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload")) {
                    using (FileStream fs = new FileStream(tempZip, FileMode.Create)) {
                        stream.CopyTo(fs);
                    }
                }
                
                Process p = new Process();
                p.StartInfo.FileName = "powershell.exe";
                p.StartInfo.Arguments = string.Format("-NoProfile -ExecutionPolicy Bypass -Command \"Expand-Archive -Path '{0}' -DestinationPath '{1}' -Force -Verbose 4>&1\"", tempZip, installDir);
                p.StartInfo.WindowStyle = ProcessWindowStyle.Hidden;
                p.StartInfo.CreateNoWindow = true;
                p.StartInfo.UseShellExecute = false;
                p.StartInfo.RedirectStandardOutput = true;
                
                p.OutputDataReceived += new DataReceivedEventHandler((sender, e) => {
                    if (!string.IsNullOrEmpty(e.Data)) {
                        string line = e.Data;
                        if (line.Contains("VERBOSE: Created '")) {
                            int start = line.IndexOf("'") + 1;
                            int end = line.LastIndexOf("'");
                            if (start > 0 && end > start) {
                                string extractedPath = line.Substring(start, end - start);
                                string fileName = Path.GetFileName(extractedPath);
                                if (!string.IsNullOrEmpty(fileName)) {
                                    UpdateStatus("Extracting: " + fileName);
                                }
                            }
                        }
                    }
                });
                
                p.Start();
                p.BeginOutputReadLine();
                p.WaitForExit();
                
                try { File.Delete(tempZip); } catch { }
                
                UpdateStatus("Creating shortcuts...");
                CreateShortcuts(installDir);
                
                UpdateStatus("Registering uninstaller...");
                CreateRegistry(installDir);
                
                UpdateStatus("Finishing up...");
                Thread.Sleep(500);
                
                Process.Start(new ProcessStartInfo() {
                    FileName = Path.Combine(installDir, "FileDestroyer.exe"),
                    WorkingDirectory = installDir,
                    UseShellExecute = true
                });
                
                if (this.InvokeRequired) {
                    this.Invoke(new Action(() => this.Close()));
                } else {
                    this.Close();
                }
                
            } catch (Exception ex) {
                MessageBox.Show("Installation failed: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                if (this.InvokeRequired) {
                    this.Invoke(new Action(() => this.Close()));
                }
            }
        }
        
        private void CreateShortcuts(string installDir) {
            string vbs = Path.Combine(Path.GetTempPath(), "fd_shortcut.vbs");
            string exePath = Path.Combine(installDir, "FileDestroyer.exe");
            string iconPath = Path.Combine(installDir, "static", "images", "icon.ico");
            
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), @"Microsoft\Windows\Start Menu\Programs");
            
            string[] lines = {
                "Set oWS = WScript.CreateObject(\"WScript.Shell\")",
                "Set oLink = oWS.CreateShortcut(\"" + Path.Combine(desktop, "File Destroyer.lnk") + "\")",
                "oLink.TargetPath = \"" + exePath + "\"",
                "oLink.WorkingDirectory = \"" + installDir + "\"",
                "oLink.IconLocation = \"" + iconPath + "\"",
                "oLink.Save",
                "Set oLink2 = oWS.CreateShortcut(\"" + Path.Combine(startMenu, "File Destroyer.lnk") + "\")",
                "oLink2.TargetPath = \"" + exePath + "\"",
                "oLink2.WorkingDirectory = \"" + installDir + "\"",
                "oLink2.IconLocation = \"" + iconPath + "\"",
                "oLink2.Save"
            };
            File.WriteAllLines(vbs, lines);
            
            Process p = Process.Start(new ProcessStartInfo() {
                FileName = "cscript.exe",
                Arguments = "//nologo \"" + vbs + "\"",
                WindowStyle = ProcessWindowStyle.Hidden,
                CreateNoWindow = true
            });
            p.WaitForExit();
            File.Delete(vbs);
        }
        
        private void CreateRegistry(string installDir) {
            string uninstaller = Path.Combine(installDir, "uninstall.bat");
            string[] lines = {
                "@echo off",
                "taskkill /IM \"FileDestroyer.exe\" /F > NUL 2>&1",
                "timeout /t 1 /nobreak > NUL",
                "del \"%USERPROFILE%\\Desktop\\File Destroyer.lnk\"",
                "del \"%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\File Destroyer.lnk\"",
                "reg delete \"HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\FileDestroyer\" /f",
                "rmdir /s /q \"%LOCALAPPDATA%\\Programs\\File Destroyer\"",
                "echo Uninstalled successfully."
            };
            File.WriteAllLines(uninstaller, lines);
            
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\FileDestroyer")) {
                key.SetValue("DisplayName", "File Destroyer");
                key.SetValue("DisplayIcon", Path.Combine(installDir, "static", "images", "icon.ico"));
                key.SetValue("UninstallString", "\"" + uninstaller + "\"");
                key.SetValue("DisplayVersion", "1.1.24");
                key.SetValue("Publisher", "Jeremy Laughlin");
            }
        }
    }
    
    public static class Program {
        [STAThread]
        public static void Main() {
            try {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new InstallerForm());
            } catch (Exception ex) {
                File.WriteAllText(Path.Combine(Path.GetTempPath(), "installer_crash.txt"), ex.ToString());
                MessageBox.Show("Fatal error: " + ex.Message);
            }
        }
    }
}
"""

def main():
    print("Building Native C# Installer...")
    output_dir = "installer_output"
    os.makedirs(output_dir, exist_ok=True)
    
    build_dir = "csharp_installer_build"
    os.makedirs(build_dir, exist_ok=True)
    
    payload_path = os.path.join(build_dir, "payload.zip")
    cs_path = os.path.join(build_dir, "installer.cs")
    
    with open(cs_path, "w", encoding="utf-8") as f:
        f.write(cs_code)
        
    print("1. Creating payload.zip...")
    import zipfile
    with zipfile.ZipFile(payload_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for item in ["FileDestroyer.exe", "main.py", "src", "static", ".venv"]:
            if os.path.exists(item):
                if os.path.isfile(item):
                    zf.write(item, item.replace("\\", "/"))
                elif os.path.isdir(item):
                    for root, dirs, files in os.walk(item):
                        for file in files:
                            filepath = os.path.join(root, file)
                            zf.write(filepath, filepath.replace("\\", "/"))
    
    print("2. Compiling C# Installer...")
    csc_path = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    icon_path = r"static\images\icon.ico"
    out_exe = os.path.abspath(os.path.join(output_dir, "FileDestroyer_Native_Setup.exe"))
    
    cmd = [
        csc_path,
        "/target:winexe",
        "/out:" + out_exe,
        "/win32icon:" + icon_path,
        "/resource:" + icon_path + ",AppIcon",
        "/resource:" + payload_path + ",Payload",
        "/reference:System.dll",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.Drawing.dll",
        cs_path
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True)
    
    if os.path.exists(out_exe) and result.returncode == 0:
        print(f"Success! Native Installer generated at: {out_exe}")
    else:
        print("Failed to generate native installer.")
        print(result.stdout)
        print(result.stderr)
        
    print("Cleaning up...")
    shutil.rmtree(build_dir, ignore_errors=True)

if __name__ == "__main__":
    main()
