[Setup]
; Application metadata
AppName=File Destroyer
AppVersion=1.1.28
AppPublisher=Jeremy Laughlin
AppPublisherURL=info@aklaughlin.com

; Installation path
DefaultDirName={localappdata}\Programs\File Destroyer
PrivilegesRequired=lowest
DefaultGroupName=File Destroyer

; The output file you will distribute to users
OutputDir=installer_output
OutputBaseFilename=FileDestroyer_Setup
SetupIconFile=static\images\icon.ico
UninstallDisplayIcon={app}\static\images\icon.ico

; Compression settings for a smaller installer footprint
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64

; Remove the legacy "Select Start Menu Folder" wizard page
DisableProgramGroupPage=yes
DisableDirPage=no

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "FileDestroyer.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "main.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "src\*"; DestDir: "{app}\src"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "static\*"; DestDir: "{app}\static"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: ".venv\*"; DestDir: "{app}\.venv"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\File Destroyer"; Filename: "{app}\FileDestroyer.exe"; IconFilename: "{app}\static\images\icon.ico"
Name: "{autodesktop}\File Destroyer"; Filename: "{app}\FileDestroyer.exe"; IconFilename: "{app}\static\images\icon.ico"

[Run]
Filename: "{app}\FileDestroyer.exe"; Flags: nowait
