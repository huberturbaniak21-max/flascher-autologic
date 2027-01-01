#define AppName "AUTO_LOGIC MS4X"
#ifndef AppVersion
  #define AppVersion "0.4.0"
#endif
#define AppExeName "AUTO_LOGIC_MS4X.exe"

[Setup]
AppId={{B1A8B92D-4D0A-4E72-9B9E-6F7D0E4A4C21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Auto_Logic
DefaultDirName={localappdata}\Programs\AUTO_LOGIC MS4X
DefaultGroupName=AUTO_LOGIC MS4X
OutputDir=..\installer-output
OutputBaseFilename=AUTO_LOGIC_MS4X_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExeName}

[Files]
Source: "..\..\AUTO_LOGIC_MS4X\dist\AUTO_LOGIC_MS4X\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Tasks]
Name: "desktopicon"; Description: "Utwórz skrót na pulpicie"; GroupDescription: "Dodatkowe skróty:"

[Icons]
Name: "{autoprograms}\AUTO_LOGIC MS4X"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\AUTO_LOGIC MS4X"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Uruchom AUTO_LOGIC MS4X"; Flags: postinstall nowait skipifsilent
