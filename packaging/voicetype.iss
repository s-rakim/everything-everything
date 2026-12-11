; VoiceType installer (Inno Setup 6). Built by packaging/build.py, which passes:
;   AppVersion, SourceDir (dist\VoiceType: VoiceType.exe + engine\), OutputDir, IconFile, ModelName,
;   WebView2 (Microsoft's small WebView2 installer, run only if the PC doesn't have WebView2 yet)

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

[InstallDelete]
; 0.3 and earlier kept everything in one folder; the speech engine now lives in engine\
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef WebView2
Source: "{#WebView2}"; DestDir: "{tmp}"; DestName: "webview2-setup.exe"; Flags: deleteafterinstall; Check: NeedsWebView2
#endif

[Icons]
Name: "{autoprograms}\VoiceType"; Filename: "{app}\VoiceType.exe"; Comment: "Offline dictation into any app"
Name: "{autodesktop}\VoiceType"; Filename: "{app}\VoiceType.exe"; Tasks: desktopicon
Name: "{userstartup}\VoiceType"; Filename: "{app}\VoiceType.exe"; Tasks: autostart

[Run]
#ifdef WebView2
Filename: "{tmp}\webview2-setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft WebView2 (VoiceType's windows need it)..."; Check: NeedsWebView2; Flags: waituntilterminated
#endif
Filename: "{app}\VoiceType.exe"; Description: "Open VoiceType now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM VoiceType.exe /F & taskkill /IM voicetype-engine.exe /F"; Flags: runhidden; RunOnceId: "StopVoiceType"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
const
  WebView2Key = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function NeedsWebView2(): Boolean;
begin
  Result := not (HasVersion(HKLM, 'SOFTWARE\WOW6432Node\' + WebView2Key) or
                 HasVersion(HKLM, 'SOFTWARE\' + WebView2Key) or
                 HasVersion(HKCU, 'Software\' + WebView2Key));
end;
