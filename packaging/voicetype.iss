; VoiceType installer (Inno Setup 6). Built by packaging/build.py, which passes:
;   AppVersion, SourceDir (the PyInstaller output), OutputDir, IconFile, ModelName

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6C1B7F0E-3A52-4E7B-9C1D-5F0A2E8B7D41}
AppName=VoiceType
AppVersion={#AppVersion}
AppVerName=VoiceType {#AppVersion}
AppPublisher=s-rakim
AppPublisherURL=https://github.com/s-rakim/everything-everything
AppSupportURL=https://github.com/s-rakim/everything-everything/issues
; installs just for you: no admin prompt
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={localappdata}\Programs\VoiceType
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableWelcomePage=yes
DisableReadyPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=VoiceType-Setup-{#AppVersion}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\VoiceType.exe
UninstallDisplayName=VoiceType
WizardStyle=modern
Compression=lzma2/ultra64
LZMAUseSeparateProcess=yes
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Messages]
FinishedLabel=VoiceType is installed. Click into Docs, Word, Notepad or WhatsApp and press Ctrl+Alt+Space to start talking.

[Tasks]
Name: "desktopicon"; Description: "Put a VoiceType icon on the desktop"
Name: "autostart"; Description: "Start VoiceType when I sign in to Windows"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\VoiceType"; Filename: "{app}\VoiceType.exe"; Comment: "Offline dictation into any app"
Name: "{autodesktop}\VoiceType"; Filename: "{app}\VoiceType.exe"; Tasks: desktopicon
Name: "{userstartup}\VoiceType"; Filename: "{app}\VoiceType.exe"; Tasks: autostart

[Run]
Filename: "{app}\VoiceType.exe"; Description: "Open VoiceType now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM VoiceType.exe /F"; Flags: runhidden; RunOnceId: "StopVoiceType"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
