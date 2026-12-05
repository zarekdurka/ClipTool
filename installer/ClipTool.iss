; Простой установщик ClipTool: спрашивает только папку установки и нужен ли
; ярлык на рабочем столе (ярлык в Пуск создаётся всегда). Устанавливает без
; прав администратора - в папку пользователя, поэтому Windows не будет
; спрашивать разрешения.
;
; Собирается программой Inno Setup Compiler (бесплатно, jrsoftware.org/isinfo.php).
; Сначала собери dist\ClipTool.exe через build.bat (или открой build.bat -
; он сам соберёт и exe, и этот установщик, если Inno Setup уже установлен).

#define MyAppName "ClipTool"
#define MyAppVersion "1.0"
#define MyAppExeName "ClipTool.exe"

[Setup]
AppId={{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist_installer
OutputBaseFilename=ClipTool-Setup
SetupIconFile=..\cliptool.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent
