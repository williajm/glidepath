; Inno Setup 6. Supply /DAppVersion=X.Y.Z and the tested portable EXE.
; Keep this ID and the installed filename stable across upgrades.
[Setup]
AppId=williajm.Glidepath
AppName=Glidepath
AppVersion={#AppVersion}
AppPublisher=James Williams
AppPublisherURL=https://williajm.github.io/glidepath/
VersionInfoVersion={#AppVersion}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Glidepath
DisableDirPage=yes
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=..\src\glidepath\gui\assets\glidepath.ico
UninstallDisplayIcon={app}\glidepath.exe
OutputDir=..\windows-release
OutputBaseFilename=glidepath-{#AppVersion}-windows-x64-setup
; Nuitka already compresses the single-file app.
Compression=none

[Files]
Source: "..\windows-release\glidepath-{#AppVersion}-windows-x64.exe"; DestDir: "{app}"; DestName: "glidepath.exe"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Glidepath"; Filename: "{app}\glidepath.exe"

[Run]
Filename: "{app}\glidepath.exe"; Description: "Launch Glidepath"; Flags: postinstall nowait skipifsilent
