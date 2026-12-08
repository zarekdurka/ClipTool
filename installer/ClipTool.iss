; Простой установщик ClipTool: спрашивает только папку установки и нужен ли
; ярлык на рабочем столе (ярлык в Пуск создаётся всегда). Устанавливает в
; Program Files, поэтому Windows спросит разрешение (UAC).
; Старая установка в папку пользователя (версия 1.1) при этом удаляется.
;
; Собирается программой Inno Setup Compiler (бесплатно, jrsoftware.org/isinfo.php).
; Сначала собери папку dist\ClipTool через build.bat (или открой build.bat -
; он сам соберёт и exe, и этот установщик, если Inno Setup уже установлен).

#define MyAppName "ClipTool"
#define MyAppVersion "1.5"
#define MyAppExeName "ClipTool.exe"

[Setup]
AppId={{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
UsedUserAreasWarning=no
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist_installer
OutputBaseFilename=ClipTool-Setup
SetupIconFile=..\cliptool.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\ClipTool\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

; убираем старую установку 1.1 из папки пользователя (иначе будут две программы)
[InstallDelete]
; при обновлении чистим служебную папку прошлой версии, чтобы не копились лишние файлы
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{localappdata}\Programs\{#MyAppName}"
Type: filesandordirs; Name: "{userprograms}\{#MyAppName}"
Type: files; Name: "{userdesktop}\{#MyAppName}.lnk"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\{{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}_is1"; Flags: deletekey

[Run]
; обычная установка: галочка «Запустить ClipTool» в конце
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser
; обновление из программы (тихая установка): запускаем сразу без вопросов
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: WizardSilent
