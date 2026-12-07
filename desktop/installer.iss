; Inno Setup script for YourInventory. Built by desktop\build.ps1 after PyInstaller.
; Installs per user (no admin prompt) into %LOCALAPPDATA%\Programs\YourInventory.
; Uninstalling removes the program only; each household's inventory folder and data stay where they chose.
#define AppVersion "1.3.0"

[Setup]
AppId={{5C1F7E0B-9C3A-4B7E-8E43-2D6B1F0A9C11}
AppName=YourInventory
AppVersion={#AppVersion}
AppPublisher=YourInventory
DefaultDirName={localappdata}\Programs\YourInventory
DefaultGroupName=YourInventory
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=YourInventory-Setup-{#AppVersion}
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\YourInventory.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "startup"; Description: "Start YourInventory when Windows starts"; Check: OfferStartupChoice
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\YourInventory\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; Versions before 1.3 were called "Home Inventory": remove the old program file and shortcuts on upgrade.
Type: files; Name: "{app}\Home Inventory.exe"
Type: files; Name: "{autoprograms}\Home Inventory.lnk"
Type: files; Name: "{autodesktop}\Home Inventory.lnk"

[Icons]
Name: "{autoprograms}\YourInventory"; Filename: "{app}\YourInventory.exe"
Name: "{autodesktop}\YourInventory"; Filename: "{app}\YourInventory.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\HomeInventory"; ValueType: dword; ValueName: "StartupConfigured"; ValueData: "1"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "YourInventory"; Flags: dontcreatekey uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "YourInventory"; ValueData: """{app}\YourInventory.exe"" --background"; Tasks: startup
; Carry "start with Windows" over from versions before 1.3 (registered as "Home Inventory").
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "YourInventory"; ValueData: """{app}\YourInventory.exe"" --background"; Check: HadOldStartup
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Home Inventory"; Flags: deletevalue dontcreatekey

[Run]
Filename: "{app}\YourInventory.exe"; Description: "Open YourInventory now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\YourInventory.exe"; Parameters: "--quit"; Flags: skipifdoesntexist runhidden

[Code]
var
  StartupConfigured: Boolean;
  OldStartup: Boolean;

function InitializeSetup: Boolean;
begin
  StartupConfigured := RegValueExists(HKCU, 'Software\HomeInventory', 'StartupConfigured');
  OldStartup := RegValueExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Home Inventory');
  Result := True;
end;

function HadOldStartup: Boolean;
begin
  Result := OldStartup;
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
  Exe := ExpandConstant('{app}\YourInventory.exe');
  { Older versions rely on Windows Restart Manager and do not understand --quit. }
  if GetVersionNumbers(Exe, VersionMS, VersionLS) and (VersionMS >= $00010002) then
    if (not Exec(Exe, '--quit', '', SW_HIDE, ewWaitUntilTerminated, ExitCode)) or (ExitCode <> 0) then
      Result := 'Quit YourInventory from the system tray, then try again.';
end;
