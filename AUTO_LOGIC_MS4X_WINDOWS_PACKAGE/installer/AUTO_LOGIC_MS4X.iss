#define AppName "AUTO_LOGIC MS4X"
#define AppVersion "0.2.0"
#define AppExeName "AUTO_LOGIC_MS4X.exe"

[Setup]
AppId={{B1A8B92D-4D0A-4E72-9B9E-6F7D0E4A4C21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Auto_Logic
DefaultDirName={autopf}\AUTO_LOGIC MS4X
DefaultGroupName=AUTO_LOGIC MS4X
OutputDir=..\installer-output
OutputBaseFilename=AUTO_LOGIC_MS4X_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#AppExeName}

[Files]
Source: "..\dist\AUTO_LOGIC_MS4X.exe"; DestDir: "{app}"; Flags: ignoreversion

[Tasks]
Name: "desktopicon"; Description: "Utwórz skrót na pulpicie"; GroupDescription: "Dodatkowe skróty:"

[Icons]
Name: "{autoprograms}\AUTO_LOGIC MS4X"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\AUTO_LOGIC MS4X"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Uruchom AUTO_LOGIC MS4X"; Flags: postinstall nowait skipifsilent
