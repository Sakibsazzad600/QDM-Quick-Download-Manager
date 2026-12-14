; Inno Setup script for QDM.  Build:  iscc /DMyAppVersion=1.0.0 installer\fastdm.iss
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "QDM"
#define MyAppExe "QDM.exe"

[Setup]
AppId={{8C1A9F2E-5B7D-4E3A-9C61-FA57D0A1B2C3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} – Quick Download Manager {#MyAppVersion}
AppPublisher=Sakib
AppPublisherURL=https://github.com/Sakibsazzad600/QDM-Quick-Download-Manager
AppSupportURL=https://github.com/Sakibsazzad600/QDM-Quick-Download-Manager/issues
AppUpdatesURL=https://github.com/Sakibsazzad600/QDM-Quick-Download-Manager/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
UsePreviousGroup=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=QDM-Setup-{#MyAppVersion}
SetupIconFile=..\app\assets\fastdm.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName} – Quick Download Manager
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=..\app\assets\wizard-side.bmp
WizardSmallImageFile=..\app\assets\wizard-small.bmp
CloseApplications=yes
RestartApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\QDM\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\extension\dist\chromium\*"; DestDir: "{app}\extension\chromium"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\extension\dist\firefox\*"; DestDir: "{app}\extension\firefox"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; leftovers from when the app was called FastDM
Type: files; Name: "{app}\FastDM.exe"
Type: filesandordirs; Name: "{autoprograms}\FastDM"
Type: files; Name: "{autodesktop}\FastDM.lnk"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\QDMAgent.exe"; Parameters: "--open"; IconFilename: "{app}\{#MyAppExe}"; AppUserModelID: "QDM.DownloadManager.1"
Name: "{group}\Browser extension folder"; Filename: "{app}\extension"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\QDMAgent.exe"; Parameters: "--open"; IconFilename: "{app}\{#MyAppExe}"; Tasks: desktopicon; AppUserModelID: "QDM.DownloadManager.1"

[Run]
Filename: "{app}\QDMAgent.exe"; Parameters: "--open"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
; after an automatic (silent) update, start the small background agent again
Filename: "{app}\QDMAgent.exe"; Flags: nowait runasoriginaluser; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM QDMAgent.exe /F"; Flags: runhidden; RunOnceId: "KillQDMAgent"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#MyAppExe} /F"; Flags: runhidden; RunOnceId: "KillQDM"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\extension"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "QDM"; ValueType: string; ValueData: """{app}\QDMAgent.exe"""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "FastDM"; ValueType: none; Flags: deletevalue dontcreatekey
