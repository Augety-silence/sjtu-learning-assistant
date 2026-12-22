#define AppName "SJTU Learning Assistant"
#ifndef AppVersion
  #define AppVersion "2.1.7"
#endif
#define RootDir SourcePath + "\.."

[Setup]
AppId={{A167694E-E57C-4B43-9272-D97F94658C1D}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=SJTU Learning Assistant
DefaultDirName={autopf}\{#AppName}
; 同版重装和旧版升级复用原安装目录及模式，不先卸载或清空资料。
UsePreviousAppDir=yes
UsePreviousPrivileges=yes
UsePreviousTasks=yes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir={#RootDir}\dist
OutputBaseFilename=SJTU-Learning-Assistant-{#AppVersion}-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
SetupIconFile={#RootDir}\packaging\app.ico
UninstallDisplayIcon={app}\SJTU Learning Assistant.exe
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
MinVersion=10.0
CloseApplications=yes
; Python 扩展也可能被旧应用占用；由 Restart Manager 提示正常关闭。
CloseApplicationsFilter=*.exe,*.dll,*.pyd,*.chm
RestartApplications=no

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#RootDir}\build\webview2\MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "{#RootDir}\scripts\install_webview2_runtime.ps1"; Flags: dontcopy
Source: "{#RootDir}\build\webview2\webview2-notice.txt"; DestDir: "{app}"; DestName: "WebView2-NOTICE.txt"; Flags: ignoreversion
Source: "{#RootDir}\dist\SJTU Learning Assistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
Root: HKCU; Subkey: "Software\Classes\sjtu-assistant"; ValueType: string; ValueName: ""; ValueData: "URL:SJTU Learning Assistant"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\sjtu-assistant"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\sjtu-assistant\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\SJTU Learning Assistant.exe"" ""%1"""

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\SJTU Learning Assistant.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\SJTU Learning Assistant.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标："

[Run]
Filename: "{app}\SJTU Learning Assistant.exe"; Description: "启动 {#AppName}"; Flags: nowait postinstall skipifsilent; Check: CanLaunchApplication

[Code]
const
  WebView2ClientKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WaitObject0 = 0;
  RuntimeTimeoutMs = 300000;

type
  TStartupInfo = record
    cb, Reserved, Desktop, Title: LongWord;
    X, Y, XSize, YSize, XCountChars, YCountChars, FillAttribute, Flags: LongWord;
    ShowWindowAndReserved2, Reserved2, StdInput, StdOutput, StdError: LongWord;
  end;
  TProcessInformation = record
    ProcessHandle, ThreadHandle, ProcessId, ThreadId: LongWord;
  end;

function CreateProcessW(ApplicationName: String; CommandLine: String;
  ProcessAttributes, ThreadAttributes: LongWord; InheritHandles: Boolean;
  CreationFlags, Environment: LongWord; CurrentDirectory: String;
  var StartupInfo: TStartupInfo; var ProcessInformation: TProcessInformation): Boolean;
  external 'CreateProcessW@kernel32.dll stdcall';
function WaitForSingleObject(Handle, Milliseconds: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function GetExitCodeProcess(Handle: LongWord; var ExitCode: LongWord): Boolean;
  external 'GetExitCodeProcess@kernel32.dll stdcall';
function TerminateProcess(Handle, ExitCode: LongWord): Boolean;
  external 'TerminateProcess@kernel32.dll stdcall';
function CloseHandle(Handle: LongWord): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

var
  RuntimeAttempted: Boolean;
  RuntimeFailure: String;

function WebView2VersionValid(const Version: String): Boolean;
var
  Remaining, Part: String;
  Separator: Integer;
  I, Value: Integer;
  HasPositive: Boolean;
begin
  Result := False;
  Remaining := Version;
  HasPositive := False;
  for I := 0 to 3 do begin
    Separator := Pos('.', Remaining);
    if I < 3 then begin
      if Separator = 0 then exit;
      Part := Copy(Remaining, 1, Separator - 1);
      Delete(Remaining, 1, Separator);
    end else begin
      if Separator <> 0 then exit;
      Part := Remaining;
    end;
    Value := StrToIntDef(Part, -1);
    if Value < 0 then exit;
    if Value > 0 then HasPositive := True;
  end;
  Result := HasPositive;
end;

function IsWebView2Installed: Boolean;
var
  Version: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM32, WebView2ClientKey, 'pv', Version) and WebView2VersionValid(Version) then
    Result := True
  else if RegQueryStringValue(HKCU, WebView2ClientKey, 'pv', Version) and WebView2VersionValid(Version) then
    Result := True;
end;

function RunRuntimeInstaller: Boolean;
var
  Startup: TStartupInfo;
  ProcessInfo: TProcessInformation;
  PowerShell, CommandLine: String;
  WaitResult, ExitCode: LongWord;
begin
  Result := False;
  Startup.Reserved := 0;
  Startup.Desktop := 0;
  Startup.Title := 0;
  Startup.X := 0;
  Startup.Y := 0;
  Startup.XSize := 0;
  Startup.YSize := 0;
  Startup.XCountChars := 0;
  Startup.YCountChars := 0;
  Startup.FillAttribute := 0;
  Startup.ShowWindowAndReserved2 := 0;
  Startup.Reserved2 := 0;
  Startup.StdInput := 0;
  Startup.StdOutput := 0;
  Startup.StdError := 0;
  Startup.cb := 68;
  Startup.Flags := 1;
  PowerShell := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
  CommandLine := '"' + PowerShell + '" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    ExpandConstant('{tmp}\install_webview2_runtime.ps1') + '" -Mode Install -Bootstrapper "' +
    ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe') + '"';
  if not CreateProcessW(PowerShell, CommandLine, 0, 0, False, $08000000, 0,
      ExpandConstant('{tmp}'), Startup, ProcessInfo) then exit;
  try
    WaitResult := WaitForSingleObject(ProcessInfo.ProcessHandle, RuntimeTimeoutMs);
    if WaitResult <> WaitObject0 then begin
      { 只终止本次创建的 PowerShell 句柄，不按进程名关闭用户应用。 }
      TerminateProcess(ProcessInfo.ProcessHandle, 1);
      WaitForSingleObject(ProcessInfo.ProcessHandle, 1000);
      exit;
    end;
    if GetExitCodeProcess(ProcessInfo.ProcessHandle, ExitCode) then
      Result := (ExitCode = 0);
  finally
    CloseHandle(ProcessInfo.ThreadHandle);
    CloseHandle(ProcessInfo.ProcessHandle);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsWebView2Installed then exit;
  { 缺少运行时必须在交互式安装器中授权。CI 静默验收需预先准备运行时。 }
  if WizardSilent then begin
    Result := '未检测到 Microsoft Edge WebView2，请双击安装器并确认安装微软运行时后重试。';
    exit;
  end;
  if RuntimeAttempted then begin
    Result := RuntimeFailure;
    exit;
  end;
  RuntimeAttempted := True;
  RuntimeFailure := '未能安装并验证 Microsoft Edge WebView2 运行时。安装已停止，请检查网络连接后重新运行安装器。';
  if not WizardSilent then begin
    if MsgBox('本应用需要 Microsoft Edge WebView2 显示界面，目前未检测到运行时。是否安装微软运行时并继续？' + #13#10 + #13#10 +
      '运行时会自动更新；SmartScreen 可能向微软发送安全检查信息。' + #13#10 +
      '微软许可：https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download' + #13#10 +
      '隐私声明：https://aka.ms/privacy' + #13#10 +
      'SmartScreen：https://learn.microsoft.com/en-us/microsoft-edge/privacy-whitepaper#smartscreen',
      mbConfirmation, MB_YESNO) <> IDYES then begin
      RuntimeFailure := '未同意安装 Microsoft Edge WebView2，应用安装已停止。';
      Result := RuntimeFailure;
      exit;
    end;
  end;
  try
    ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
    ExtractTemporaryFile('install_webview2_runtime.ps1');
    if RunRuntimeInstaller and IsWebView2Installed then exit;
  except
    Log('WebView2 准备失败：临时文件提取或运行失败。');
  end;
  Result := RuntimeFailure;
end;

function CanLaunchApplication: Boolean;
begin
  Result := IsWebView2Installed;
end;
