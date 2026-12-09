#ifndef MyAppVersion
  #define MyAppVersion "0.1.0"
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
OutputBaseFilename=MoFu-Setup-{#MyAppVersion}
SetupIconFile=..\src\mofu\web\mofu.ico
UninstallDisplayIcon={app}\MoFu.exe
CloseApplications=force
RestartApplications=no
DiskSpanning=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\MoFu\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\MoFu"; Filename: "{app}\MoFu.exe"
Name: "{autodesktop}\MoFu"; Filename: "{app}\MoFu.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\MoFu.exe"; Description: "{cm:LaunchProgram,MoFu}"; Flags: nowait postinstall skipifsilent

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

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not WebView2Installed() then
    if MsgBox('MoFu needs Microsoft Edge WebView2, which is not installed on this computer.' + #13#10 +
              'Install it first from https://developer.microsoft.com/microsoft-edge/webview2/ (Evergreen Runtime), then run this setup again.' + #13#10#13#10 +
              'Continue anyway?', mbConfirmation, MB_YESNO) = IDNO then
      Result := False;
end;
