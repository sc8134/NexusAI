; Inno Setup Script for NexusAI Desktop App
; Compile with: ISCC.exe installer.iss

#define AppName "NexusAI"
#define AppVersion "0.1.0"
#define AppPublisher "NexusAI Team"
#define AppURL "https://github.com/sc8134/nexus-ai"
#define AppExeName "NexusAI.exe"

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
AllowNoIcons=yes
OutputDir={#OutputDir}
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=..\..\assets\brand\icon.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
InstallMode=peruser
DisableDirPage=yes
DisableProgramGroupPage=yes
CreateUninstallRegKey=yes
UninstallDisplayIcon={app}\{#AppExeName}
AppCopyright=Proprietary, all rights reserved

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Start NexusAI at sign-in"; GroupDescription: "Additional options:"; Flags: unchecked
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional options:"; Flags: unchecked

[Files]
Source: "..\..\dist\NexusAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{commondesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\{#AppExeName}"; Parameters: "--unregister"; Flags: waituntilterminated runhidden

[Registry]
; Register nexus:// protocol
Root: HKCU; Subkey: "Software\Classes\nexus"; ValueType: string; ValueData: "URL:NexusAI Desktop Agent"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\nexus"; ValueName: "URL Protocol"; ValueType: string; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\nexus\DefaultIcon"; ValueType: string; ValueData: "{app}\{#AppExeName},1"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\nexus\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExeName}"" --protocol ""%1"""; Flags: uninsdeletekey

; Autostart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExeName}"" --minimized"; Check: TasksSelected('autostart'); Flags: uninsdeletevalue

[Code]
function InitializeSetup(): Boolean;
begin
  // Check if app is running and ask to close
  if IsAppRunning('NexusAI.exe') then
    if MsgBox('NexusAI is currently running. Please close it before installing.', mbInformation, MB_OK) = IDOK then
      Result := False
    else
      Result := True
  else
    Result := True;
end;

function IsAppRunning(const FileName: string): Boolean;
var
  FSWbemLocator, FWMIService, FWbemObjectSet, FWbemObject: Variant;
  Enum: IEnumVariant;
  Value: Cardinal;
begin
  Result := False;
  try
    FSWbemLocator := CreateOleObject('WbemScripting.SWbemLocator');
    FWMIService := FSWbemLocator.ConnectServer('.', 'root\CIMV2');
    FWbemObjectSet := FWMIService.ExecQuery('SELECT Name FROM Win32_Process WHERE Name = ''' + FileName + '''');
    Enum := (FWbemObjectSet._NewEnum) as IEnumVariant;
    while Enum.Next(1, FWbemObject, Value) = S_OK do
      Result := True;
  except
    Result := False;
  end;
end;