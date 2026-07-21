"""
Build script for compiling the Native C# Launcher.

This script generates a small, lightweight C# executable (`FileDestroyer.exe`) that
silently launches the Python backend in the background without spawning a console window.
It explicitly sets the working directory to ensure relative paths resolve correctly.
"""

import os
import subprocess

CS_CODE = """
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;

[assembly: AssemblyTitle("File Destroyer")]
[assembly: AssemblyProduct("File Destroyer")]
[assembly: AssemblyDescription("File Destroyer Offline Edition")]
[assembly: AssemblyCompany("Jeremy Laughlin")]
[assembly: AssemblyFileVersion("1.1.28.0")]

namespace Launcher {
    class Program {
        static void Main(string[] args) {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;

            string pythonPath = Path.Combine(baseDir, ".venv", "Scripts", "pythonw.exe");
            if (!File.Exists(pythonPath)) {
                pythonPath = "pythonw.exe";
            }

            string mainPath = Path.Combine(baseDir, "main.py");

            ProcessStartInfo startInfo = new ProcessStartInfo();
            startInfo.FileName = pythonPath;
            startInfo.Arguments = "\\"" + mainPath + "\\"";
            startInfo.WorkingDirectory = baseDir;
            startInfo.UseShellExecute = false;
            startInfo.CreateNoWindow = true;

            try {
                Process.Start(startInfo);
            } catch (Exception ex) {
                // Ignore
            }
        }
    }
}
"""

def main():
    """Main build function."""
    with open("launcher.cs", "w", encoding="utf-8") as f:
        f.write(CS_CODE)

    csc_path = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    icon_path = r"static\images\icon.ico"
    out_path = "FileDestroyer.exe"

    cmd = [csc_path, "/target:winexe", f"/win32icon:{icon_path}", f"/out:{out_path}", "launcher.cs"]

    print("Compiling...")
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if not result.returncode:
        print("Success! FileDestroyer.exe created.")
    else:
        print("Error:")
        print(result.stdout)
        print(result.stderr)

    if os.path.exists("launcher.cs"):
        os.remove("launcher.cs")

if __name__ == "__main__":
    main()
