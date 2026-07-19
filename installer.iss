[Setup]
; Application metadata
AppName=File Destroyer
AppVersion=1.1.4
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
; Pull the finalized executable from PyInstaller's dist folder
Source: "dist\File Destroyer.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Start Menu Shortcut
Name: "{group}\File Destroyer"; Filename: "{app}\File Destroyer.exe"; IconFilename: "{app}\File Destroyer.exe"
; Start Menu Uninstall Shortcut
Name: "{group}\Uninstall File Destroyer"; Filename: "{uninstallexe}"
; Optional Desktop Shortcut
Name: "{autodesktop}\File Destroyer"; Filename: "{app}\File Destroyer.exe"; Tasks: desktopicon

[Run]
; Option to launch the app immediately after the installer finishes
Filename: "{app}\File Destroyer.exe"; Description: "Launch File Destroyer"; Flags: nowait postinstall skipifsilent

