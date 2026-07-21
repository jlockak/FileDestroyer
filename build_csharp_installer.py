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
import zipfile

def _create_payload_zip(payload_path):
    """Helper to create the payload zip."""
    with zipfile.ZipFile(payload_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for item in ["FileDestroyer.exe", "main.py", "src", "static", ".venv"]:
            if os.path.exists(item):
                if os.path.isfile(item):
                    zf.write(item, item.replace("\\\\", "/"))
                elif os.path.isdir(item):
                    for root, _dirs, files in os.walk(item):
                        for file in files:
                            filepath = os.path.join(root, file)
                            zf.write(filepath, filepath.replace("\\\\", "/"))

CS_CODE = r"""
using System;
using System.IO;
using System.IO.Compression;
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
[assembly: AssemblyFileVersion("1.1.29.0")]

namespace Installer {
    public class InstallerForm : Form {
        private ProgressBar progressBar;
        private Label statusLabel;
        private TextBox pathBox;
        private Button browseBtn;
        private Button installBtn;
        private CheckBox chkEula;
        private CheckBox chkDesktop;
        private CheckBox chkStartMenu;
        private CheckBox chkLaunch;
        private TextBox eulaBox;
        private string targetInstallDir;

        public InstallerForm() {
            try {
                this.Icon = new Icon(Assembly.GetExecutingAssembly().GetManifestResourceStream("AppIcon"));
            } catch { }

            this.Text = "File Destroyer Setup";
            this.Size = new Size(500, 480);
            this.StartPosition = FormStartPosition.CenterScreen;
            this.FormBorderStyle = FormBorderStyle.FixedDialog;
            this.MaximizeBox = false;
            this.MinimizeBox = false;
            this.BackColor = Color.FromArgb(30, 30, 30);
            this.ForeColor = Color.White;

            Label title = new Label();
            title.Text = "File Destroyer Installation";
            title.Font = new Font("Segoe UI", 16, FontStyle.Bold);
            title.Location = new Point(20, 15);
            title.Size = new Size(440, 35);
            this.Controls.Add(title);

            eulaBox = new TextBox();
            eulaBox.Multiline = true;
            eulaBox.ScrollBars = ScrollBars.Vertical;
            eulaBox.ReadOnly = true;
            eulaBox.Location = new Point(20, 60);
            eulaBox.Size = new Size(440, 120);
            eulaBox.BackColor = Color.FromArgb(40, 40, 40);
            eulaBox.ForeColor = Color.White;
            eulaBox.Font = new Font("Segoe UI", 9);
            eulaBox.Text = "END USER LICENSE AGREEMENT\r\n\r\nBy installing this software, you agree to the terms of use. This software is provided 'as-is', without any express or implied warranty. In no event will the authors be held liable for any damages arising from the use of this software.\r\n\r\nYou are granted a license to use this software on your corporate network.\r\n";
            this.Controls.Add(eulaBox);

            chkEula = new CheckBox();
            chkEula.Text = "I accept the agreement";
            chkEula.Font = new Font("Segoe UI", 9);
            chkEula.Location = new Point(20, 190);
            chkEula.Size = new Size(300, 20);
            chkEula.CheckedChanged += new EventHandler(ChkEula_CheckedChanged);
            this.Controls.Add(chkEula);

            Label pathLabel = new Label();
            pathLabel.Text = "Installation Folder:";
            pathLabel.Font = new Font("Segoe UI", 9);
            pathLabel.Location = new Point(20, 225);
            pathLabel.Size = new Size(360, 15);
            this.Controls.Add(pathLabel);

            pathBox = new TextBox();
            pathBox.Location = new Point(20, 245);
            pathBox.Size = new Size(350, 23);
            pathBox.Font = new Font("Segoe UI", 9);
            pathBox.Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "File Destroyer");
            pathBox.BackColor = Color.FromArgb(40, 40, 40);
            pathBox.ForeColor = Color.White;
            pathBox.BorderStyle = BorderStyle.FixedSingle;
            this.Controls.Add(pathBox);

            browseBtn = new Button();
            browseBtn.Text = "Browse...";
            browseBtn.Font = new Font("Segoe UI", 9);
            browseBtn.Location = new Point(380, 243);
            browseBtn.Size = new Size(80, 26);
            browseBtn.FlatStyle = FlatStyle.Flat;
            browseBtn.Click += new EventHandler(BrowseBtn_Click);
            this.Controls.Add(browseBtn);

            chkDesktop = new CheckBox();
            chkDesktop.Text = "Create Desktop Shortcut";
            chkDesktop.Font = new Font("Segoe UI", 9);
            chkDesktop.Location = new Point(20, 280);
            chkDesktop.Size = new Size(200, 20);
            chkDesktop.Checked = true;
            this.Controls.Add(chkDesktop);

            chkStartMenu = new CheckBox();
            chkStartMenu.Text = "Create Start Menu Shortcut";
            chkStartMenu.Font = new Font("Segoe UI", 9);
            chkStartMenu.Location = new Point(220, 280);
            chkStartMenu.Size = new Size(200, 20);
            chkStartMenu.Checked = true;
            this.Controls.Add(chkStartMenu);

            chkLaunch = new CheckBox();
            chkLaunch.Text = "Launch File Destroyer now";
            chkLaunch.Font = new Font("Segoe UI", 9);
            chkLaunch.Location = new Point(20, 310);
            chkLaunch.Size = new Size(300, 20);
            chkLaunch.Checked = true;
            chkLaunch.Visible = false; // Show later
            this.Controls.Add(chkLaunch);

            installBtn = new Button();
            installBtn.Text = "Install";
            installBtn.Font = new Font("Segoe UI", 10, FontStyle.Bold);
            installBtn.Location = new Point(360, 390);
            installBtn.Size = new Size(100, 35);
            installBtn.FlatStyle = FlatStyle.Flat;
            installBtn.BackColor = Color.FromArgb(0, 122, 204);
            installBtn.Enabled = false;
            installBtn.Click += new EventHandler(InstallBtn_Click);
            this.Controls.Add(installBtn);

            statusLabel = new Label();
            statusLabel.Text = "Ready to install.";
            statusLabel.Font = new Font("Segoe UI", 9);
            statusLabel.Location = new Point(20, 360);
            statusLabel.Size = new Size(440, 20);
            this.Controls.Add(statusLabel);

            progressBar = new ProgressBar();
            progressBar.Style = ProgressBarStyle.Continuous;
            progressBar.Location = new Point(20, 385);
            progressBar.Size = new Size(320, 20);
            progressBar.Visible = false;
            this.Controls.Add(progressBar);
        }

        private void ChkEula_CheckedChanged(object sender, EventArgs e) {
            installBtn.Enabled = chkEula.Checked;
        }

        private void BrowseBtn_Click(object sender, EventArgs e) {
            using (FolderBrowserDialog fbd = new FolderBrowserDialog()) {
                fbd.Description = "Select installation folder";
                fbd.SelectedPath = pathBox.Text;
                if (fbd.ShowDialog() == DialogResult.OK) {
                    pathBox.Text = Path.Combine(fbd.SelectedPath, "File Destroyer");
                }
            }
        }

        private void InstallBtn_Click(object sender, EventArgs e) {
            if (installBtn.Text == "Finish") {
                if (chkLaunch.Checked) {
                    try {
                        Process.Start(new ProcessStartInfo() {
                            FileName = Path.Combine(targetInstallDir, "FileDestroyer.exe"),
                            WorkingDirectory = targetInstallDir,
                            UseShellExecute = true
                        });
                    } catch { }
                }
                this.Close();
                return;
            }

            targetInstallDir = pathBox.Text;
            if (string.IsNullOrWhiteSpace(targetInstallDir)) {
                MessageBox.Show("Please enter a valid path.");
                return;
            }

            pathBox.Enabled = false;
            browseBtn.Enabled = false;
            installBtn.Enabled = false;
            chkEula.Enabled = false;
            chkDesktop.Enabled = false;
            chkStartMenu.Enabled = false;
            
            progressBar.Visible = true;
            statusLabel.Text = "Initializing...";
            
            Thread thread = new Thread(new ThreadStart(InstallProcess));
            thread.Start();
        }

        private void UpdateStatus(string text, int progress = -1) {
            if (this.InvokeRequired) {
                this.Invoke(new Action(() => UpdateStatus(text, progress)));
                return;
            }
            statusLabel.Text = text;
            if (progress >= 0 && progress <= 100) {
                progressBar.Value = progress;
            }
        }

        private void InstallationComplete() {
            if (this.InvokeRequired) {
                this.Invoke(new Action(InstallationComplete));
                return;
            }
            statusLabel.Text = "Installation successful!";
            progressBar.Value = 100;
            chkLaunch.Visible = true;
            installBtn.Text = "Finish";
            installBtn.Enabled = true;
        }

        private void InstallProcess() {
            try {
                string installDir = targetInstallDir;
                bool createDesktop = chkDesktop.Checked;
                bool createStart = chkStartMenu.Checked;

                UpdateStatus("Preparing installation directory...", 10);
                if (!Directory.Exists(installDir)) {
                    Directory.CreateDirectory(installDir);
                }

                UpdateStatus("Extracting files natively...", 30);
                string tempZip = Path.Combine(Path.GetTempPath(), "payload_" + Guid.NewGuid().ToString() + ".zip");

                using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload")) {
                    using (FileStream fs = new FileStream(tempZip, FileMode.Create)) {
                        stream.CopyTo(fs);
                    }
                }

                UpdateStatus("Unzipping payload...", 50);
                using (ZipArchive archive = ZipFile.OpenRead(tempZip)) {
                    foreach (ZipArchiveEntry entry in archive.Entries) {
                        string destPath = Path.GetFullPath(Path.Combine(installDir, entry.FullName));
                        if (destPath.StartsWith(Path.GetFullPath(installDir), StringComparison.OrdinalIgnoreCase)) {
                            if (entry.FullName.EndsWith("/") || entry.FullName.EndsWith("\\")) {
                                Directory.CreateDirectory(destPath);
                            } else {
                                Directory.CreateDirectory(Path.GetDirectoryName(destPath));
                                entry.ExtractToFile(destPath, true);
                            }
                        }
                    }
                }
                try { File.Delete(tempZip); } catch { }

                UpdateStatus("Creating shortcuts...", 80);
                CreateShortcuts(installDir, createDesktop, createStart);

                UpdateStatus("Registering uninstaller...", 95);
                CreateRegistry(installDir);

                InstallationComplete();

            } catch (Exception ex) {
                MessageBox.Show("Installation failed: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                if (this.InvokeRequired) {
                    this.Invoke(new Action(() => this.Close()));
                }
            }
        }

        private void CreateShortcuts(string installDir, bool desktopChecked, bool startChecked) {
            string exePath = Path.Combine(installDir, "FileDestroyer.exe");
            string iconPath = Path.Combine(installDir, "static", "images", "icon.ico");

            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), @"Microsoft\Windows\Start Menu\Programs");

            Type t = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(t);

            if (desktopChecked) {
                try {
                    dynamic link1 = shell.CreateShortcut(Path.Combine(desktop, "File Destroyer.lnk"));
                    link1.TargetPath = exePath;
                    link1.WorkingDirectory = installDir;
                    link1.IconLocation = iconPath;
                    link1.Save();
                } catch { }
            }

            if (startChecked) {
                try {
                    dynamic link2 = shell.CreateShortcut(Path.Combine(startMenu, "File Destroyer.lnk"));
                    link2.TargetPath = exePath;
                    link2.WorkingDirectory = installDir;
                    link2.IconLocation = iconPath;
                    link2.Save();
                } catch { }
            }
        }

        private void CreateRegistry(string installDir) {
            string uninstaller = Path.Combine(installDir, "Uninstall.exe");
            File.Copy(Assembly.GetExecutingAssembly().Location, uninstaller, true);

            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\FileDestroyer")) {
                key.SetValue("DisplayName", "File Destroyer");
                key.SetValue("DisplayIcon", Path.Combine(installDir, "static", "images", "icon.ico"));
                key.SetValue("UninstallString", "\"" + uninstaller + "\" /uninstall");
                key.SetValue("DisplayVersion", "1.1.28");
                key.SetValue("Publisher", "Jeremy Laughlin");
            }
        }
    }

    public static class Program {
        [STAThread]
        public static void Main(string[] args) {
            if (args.Length > 0 && args[0] == "/uninstall") {
                Uninstall();
                return;
            }
            try {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new InstallerForm());
            } catch (Exception ex) {
                File.WriteAllText(Path.Combine(Path.GetTempPath(), "installer_crash.txt"), ex.ToString());
                MessageBox.Show("Fatal error: " + ex.Message);
            }
        }

        private static void Uninstall() {
            try {
                foreach (var p in Process.GetProcessesByName("FileDestroyer")) {
                    try { p.Kill(); } catch { }
                }
                Thread.Sleep(1000);
                
                string installDir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
                string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                string startMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), @"Microsoft\Windows\Start Menu\Programs");
                
                try { File.Delete(Path.Combine(desktop, "File Destroyer.lnk")); } catch { }
                try { File.Delete(Path.Combine(startMenu, "File Destroyer.lnk")); } catch { }
                
                try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\FileDestroyer", false); } catch { }
                
                Process proc = new Process();
                proc.StartInfo.FileName = "cmd.exe";
                proc.StartInfo.Arguments = string.Format("/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q \"{0}\"", installDir);
                proc.StartInfo.WindowStyle = ProcessWindowStyle.Hidden;
                proc.StartInfo.CreateNoWindow = true;
                proc.Start();
                
                MessageBox.Show("File Destroyer uninstalled successfully.", "Uninstall");
            } catch (Exception ex) {
                MessageBox.Show("Uninstall error: " + ex.Message);
            }
        }
    }
}
"""

def main():
    """Main build function."""
    print("Building Native C# Installer...")
    output_dir = "installer_output"
    os.makedirs(output_dir, exist_ok=True)

    build_dir = "csharp_installer_build"
    os.makedirs(build_dir, exist_ok=True)

    payload_path = os.path.join(build_dir, "payload.zip")
    cs_path = os.path.join(build_dir, "installer.cs")

    with open(cs_path, "w", encoding="utf-8") as f:
        f.write(CS_CODE)

    print("1. Creating payload.zip...")
    _create_payload_zip(payload_path)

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
        "/reference:Microsoft.CSharp.dll",
        "/reference:System.IO.Compression.dll",
        "/reference:System.IO.Compression.FileSystem.dll",
        cs_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if not result.returncode:
        print(f"Success! Native Installer generated at: {out_exe}")
        shutil.copy2(payload_path, os.path.join(output_dir, "update_1.1.29.zip"))
    else:
        print("Failed to generate native installer.")
        print(result.stdout)
        print(result.stderr)

    print("Cleaning up...")
    shutil.rmtree(build_dir, ignore_errors=True)

if __name__ == "__main__":
    main()
