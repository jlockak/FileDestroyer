#ifndef StageDir
#define StageDir "build\native-stage"
#endif

[Setup]
AppName=File Destroyer
AppVersion=1.1.30
AppPublisher=Jeremy Laughlin
DefaultDirName={localappdata}\Programs\File Destroyer
PrivilegesRequired=lowest
DefaultGroupName=File Destroyer
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=FileDestroyer_Qt_Setup
SetupIconFile=ui\icons\icon.ico
UninstallDisplayIcon={app}\bin\FileDestroyer.exe
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\File Destroyer"; Filename: "{app}\bin\FileDestroyer.exe"
Name: "{autodesktop}\File Destroyer"; Filename: "{app}\bin\FileDestroyer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\bin\FileDestroyer.exe"; Flags: nowait postinstall skipifsilent
Filename: "{app}\bin\FileDestroyer.exe"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATEPATH|}') <> '';
end;
