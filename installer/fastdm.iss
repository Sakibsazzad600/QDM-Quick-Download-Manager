; Inno Setup script for FastDM.  Build:  iscc /DMyAppVersion=1.0.0 installer\fastdm.iss
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "FastDM"
#define MyAppExe "FastDM.exe"

[Setup]
AppId={{8C1A9F2E-5B7D-4E3A-9C61-FA57D0A1B2C3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Sakib
AppPublisherURL=https://github.com/Sakibsazzad600/fastdm
AppSupportURL=https://github.com/Sakibsazzad600/fastdm/issues
AppUpdatesURL=https://github.com/Sakibsazzad600/fastdm/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=FastDM-Setup-{#MyAppVersion}
SetupIconFile=..\app\assets\fastdm.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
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
Source: "..\dist\FastDM\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\extension\dist\chromium\*"; DestDir: "{app}\extension\chromium"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\extension\dist\firefox\*"; DestDir: "{app}\extension\firefox"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; AppUserModelID: "FastDM.DownloadManager.1"
Name: "{group}\Browser extension folder"; Filename: "{app}\extension"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon; AppUserModelID: "FastDM.DownloadManager.1"

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#MyAppExe} /F"; Flags: runhidden; RunOnceId: "KillFastDM"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\extension"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "FastDM"; Flags: dontcreatekey uninsdeletevalue
