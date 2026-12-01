; Inno Setup script for Home Inventory. Built by desktop\build.ps1 after PyInstaller.
; Installs per user (no admin prompt) into %LOCALAPPDATA%\Programs\Home Inventory.
; Uninstalling removes the program only; each household's inventory folder and data stay where they chose.
#define AppVersion "1.2.0"

[Setup]
AppId={{5C1F7E0B-9C3A-4B7E-8E43-2D6B1F0A9C11}
AppName=Home Inventory
AppVersion={#AppVersion}
AppPublisher=Home Inventory
DefaultDirName={localappdata}\Programs\Home Inventory
DefaultGroupName=Home Inventory
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=HomeInventory-Setup-{#AppVersion}
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\Home Inventory.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "startup"; Description: "Start Home Inventory when Windows starts"; Check: OfferStartupChoice
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Home Inventory\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Home Inventory"; Filename: "{app}\Home Inventory.exe"
Name: "{autodesktop}\Home Inventory"; Filename: "{app}\Home Inventory.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\HomeInventory"; ValueType: dword; ValueName: "StartupConfigured"; ValueData: "1"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Home Inventory"; Flags: dontcreatekey uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Home Inventory"; ValueData: """{app}\Home Inventory.exe"" --background"; Tasks: startup

[Run]
Filename: "{app}\Home Inventory.exe"; Description: "Open Home Inventory now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Home Inventory.exe"; Parameters: "--quit"; Flags: skipifdoesntexist runhidden

[Code]
var
  StartupConfigured: Boolean;

function InitializeSetup: Boolean;
begin
  StartupConfigured := RegValueExists(HKCU, 'Software\HomeInventory', 'StartupConfigured');
  Result := True;
end;

function OfferStartupChoice: Boolean;
begin
  Result := not StartupConfigured;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Exe: String;
  VersionMS, VersionLS: Cardinal;
  ExitCode: Integer;
begin
  Result := '';
  Exe := ExpandConstant('{app}\Home Inventory.exe');
  { Older versions rely on Windows Restart Manager and do not understand --quit. }
  if GetVersionNumbers(Exe, VersionMS, VersionLS) and (VersionMS >= $00010002) then
    if (not Exec(Exe, '--quit', '', SW_HIDE, ewWaitUntilTerminated, ExitCode)) or (ExitCode <> 0) then
      Result := 'Quit Home Inventory from the system tray, then try again.';
end;
