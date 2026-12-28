; packaging/windows/postprocess.iss
; dist\postprocess (from postprocess.spec) → dist\PostProcess-Setup.exe:  iscc /DVersion=1.0.0 packaging\windows\postprocess.iss
[Setup]
AppId={{6E0B6C1C-6A0E-4B58-9C5B-2B7A7C0E3F51}
AppName=PostProcess
AppVersion={#Version}
AppPublisher=prod_pk
AppPublisherURL=https://github.com/pikruse/postprocess
DefaultDirName={autopf}\PostProcess
; Just for this user, so nobody needs an administrator password
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
; Otherwise an update from Runout, the old name, would stay in Runout's folder
UsePreviousAppDir=no
LicenseFile=..\..\LICENSE
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\postprocess.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
OutputDir=..\..\dist
OutputBaseFilename=PostProcess-Setup

[InstallDelete]
; Leftovers of an older version would be loaded along with the new one
Type: filesandordirs; Name: "{app}\_internal"
; The app under its old name. Its settings are somewhere else, and src/app.py brings them over
Type: filesandordirs; Name: "{autopf}\Runout"
Type: files; Name: "{autoprograms}\Runout.lnk"
Type: files; Name: "{autodesktop}\Runout.lnk"

[Files]
Source: "..\..\dist\postprocess\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Tasks]
Name: desktop; Description: "Put PostProcess on the desktop"

[Icons]
; src/system.py sends notifications as "PostProcess", which Windows looks up here
Name: "{autoprograms}\PostProcess"; Filename: "{app}\postprocess.exe"; AppUserModelID: "PostProcess"
Name: "{autodesktop}\PostProcess"; Filename: "{app}\postprocess.exe"; AppUserModelID: "PostProcess"; Tasks: desktop

[Run]
Filename: "{app}\postprocess.exe"; Description: "Open PostProcess"; Flags: postinstall nowait skipifsilent
