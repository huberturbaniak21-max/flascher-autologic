#ifndef AppVersion
#define AppVersion "0.4.7"
#endif

[Setup]
AppId={{B35D879F-AE4C-4B49-8175-2F46AE4AB1F8}
AppName=AUTO_LOGIC MS4X
AppVersion={#AppVersion}
AppPublisher=AUTO_LOGIC
DefaultDirName={localappdata}\Programs\AUTO_LOGIC MS4X
DefaultGroupName=AUTO_LOGIC MS4X
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\artifacts
OutputBaseFilename=AUTO_LOGIC_MS4X_Setup_{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\AUTO_LOGIC_MS4X.exe

[Files]
Source: "..\dist\AUTO_LOGIC_MS4X\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\AUTO_LOGIC MS4X"; Filename: "{app}\AUTO_LOGIC_MS4X.exe"
Name: "{group}\AUTO_LOGIC MS4X"; Filename: "{app}\AUTO_LOGIC_MS4X.exe"
