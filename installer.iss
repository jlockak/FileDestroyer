[Setup]
; Application metadata
AppName=File Destroyer
AppVersion=1.1.7
AppPublisher=Jeremy Laughlin
AppPublisherURL=info@aklaughlin.com

; Where the app installs (e.g., C:\Program Files\File Destroyer)
DefaultDirName={autopf}\File Destroyer
DefaultGroupName=File Destroyer

; The output file you will distribute to users
OutputDir=installer_output
OutputBaseFilename=FileDestroyer_Setup
SetupIconFile=static\images\icon.ico

; Compression settings for a smaller installer footprint
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64

; Remove the legacy "Select Start Menu Folder" wizard page
DisableProgramGroupPage=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
; The custom C# bootstrapper
Source: "FileDestroyer.exe"; DestDir: "{app}"; Flags: ignoreversion
; Core application files
Source: "main.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "static\*"; DestDir: "{app}\static"; Flags: ignoreversion recursesubdirs createallsubdirs
; The Python virtual environment (dependencies)
Source: ".venv\*"; DestDir: "{app}\.venv"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Start Menu Shortcut
Name: "{group}\File Destroyer"; Filename: "{app}\FileDestroyer.exe"; IconFilename: "{app}\FileDestroyer.exe"
; Start Menu Uninstall Shortcut
Name: "{group}\Uninstall File Destroyer"; Filename: "{uninstallexe}"
; Optional Desktop Shortcut
Name: "{autodesktop}\File Destroyer"; Filename: "{app}\FileDestroyer.exe"; Tasks: desktopicon

[Run]
; Option to launch the app immediately after the installer finishes
Filename: "{app}\FileDestroyer.exe"; Description: "Launch File Destroyer"; Flags: nowait postinstall skipifsilent

