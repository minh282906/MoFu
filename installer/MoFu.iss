#ifndef MyAppVersion
  #define MyAppVersion "0.2.2"
#endif

[Setup]
AppId={{3E1B6B7A-52F4-4C0D-9B7E-6F0A1D2C8E41}
AppName=MoFu
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\MoFu
DefaultGroupName=MoFu
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
Compression=lzma2/fast
SolidCompression=no
WizardStyle=modern
OutputDir=..\dist
; ISCC /DUpdateOnly builds the small update: the program without the models, run over an existing folder
#ifdef UpdateOnly
OutputBaseFilename=MoFu-Update-{#MyAppVersion}
Uninstallable=no
#else
OutputBaseFilename=MoFu-Setup-{#MyAppVersion}
#endif
SetupIconFile=..\src\mofu\web\mofu.ico
UninstallDisplayIcon={app}\MoFu.exe
CloseApplications=force
RestartApplications=no
DiskSpanning=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

#ifndef UpdateOnly
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

#endif

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\models\detector\manga-text.onnx"

[Files]
#ifdef UpdateOnly
Source: "..\dist\MoFu\*"; DestDir: "{app}"; Excludes: "\models\hayai-onnx,\models\ogkalu,\models\paddleocr-vl-manga,\models\llama"; Flags: ignoreversion recursesubdirs createallsubdirs
#else
Source: "..\dist\MoFu\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

; files an update added are not in the installer's own list of what to remove
[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

#ifndef UpdateOnly
[Icons]
Name: "{autoprograms}\MoFu"; Filename: "{app}\MoFu.exe"; AppUserModelID: "MoFu.App"
Name: "{autodesktop}\MoFu"; Filename: "{app}\MoFu.exe"; Tasks: desktopicon; AppUserModelID: "MoFu.App"

#endif

[Run]
#ifdef UpdateOnly
; started again even when the update ran silently; --takeover: wait for the old program to be gone
Filename: "{app}\MoFu.exe"; Parameters: "--takeover"; Flags: nowait
#else
Filename: "{app}\MoFu.exe"; Description: "{cm:LaunchProgram,MoFu}"; Flags: nowait postinstall skipifsilent shellexec
#endif

[Code]
// The window is a web page shown by Microsoft's WebView2, which Windows 10/11 normally already has.
function WebView2Installed(): Boolean;
var
  version: String;
begin
  Result := RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', version)
         or RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', version);
  if Result then
    Result := (version <> '') and (version <> '0.0.0.0');
end;

#ifdef UpdateOnly
// only over a MoFu that is already there with its models
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not FileExists(ExpandConstant('{app}\MoFu.exe')) or not DirExists(ExpandConstant('{app}\models')) then
    Result := 'This update is for an existing MoFu folder, and there is none here. Download the full installer instead.';
end;
#endif

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not WebView2Installed() then
    if MsgBox('MoFu needs Microsoft Edge WebView2, which is not installed on this computer.' + #13#10 +
              'Install it first from https://developer.microsoft.com/microsoft-edge/webview2/ (Evergreen Runtime), then run this setup again.' + #13#10#13#10 +
              'Continue anyway?', mbConfirmation, MB_YESNO) = IDNO then
      Result := False;
end;
