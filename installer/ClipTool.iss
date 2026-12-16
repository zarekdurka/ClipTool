; Установщик ClipTool. При первой установке спрашивает: «Только для меня»
; (без запросов Windows при обновлении) или «Для всех» (Program Files, с UAC).
; При обновлениях используется тот же вариант, что был выбран раньше.
;
; Собирается программой Inno Setup Compiler через build.bat.

#define MyAppName "ClipTool"
#define MyAppVersion "2.12"
#define MyAppExeName "ClipTool.exe"
#ifndef ClipToolDist
  #define ClipToolDist "..\dist\ClipTool"
#endif

[Setup]
AppId={{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppName}
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousPrivileges=yes
UsedUserAreasWarning=no
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\installer
OutputBaseFilename=ClipTool-Payload
SetupIconFile=..\cliptool.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

; окно выбора варианта установки
[Messages]
russian.PrivilegesRequiredOverrideTitle=Установка ClipTool
russian.PrivilegesRequiredOverrideInstruction=Как установить ClipTool?
russian.PrivilegesRequiredOverrideText2=Возможности программы в обоих вариантах одинаковые. Отличаются только папка и то, будет ли Windows спрашивать разрешение. Если не знаете, что выбрать, берите первый.
russian.PrivilegesRequiredOverrideCurrentUserRecommended=Только для меня (советую)%nОбновления ставятся без вопросов Windows. В Program Files этот вариант установить нельзя.
russian.PrivilegesRequiredOverrideAllUsers=Для всех пользователей компьютера%nМожно в Program Files. Windows будет спрашивать разрешение при установке и каждом обновлении.
english.PrivilegesRequiredOverrideText2=ClipTool works the same either way. Only the folder and the Windows permission prompt differ.
english.PrivilegesRequiredOverrideCurrentUserRecommended=Just for me (recommended)%nUpdates install without Windows prompts. Program Files is not available.
english.PrivilegesRequiredOverrideAllUsers=For all users of this PC%nAllows Program Files. Windows asks for permission on install and every update.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#ClipToolDist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

; убираем старую установку 1.1 из папки пользователя (иначе будут две программы)
[InstallDelete]
; при обновлении чистим служебную папку прошлой версии, чтобы не копились лишние файлы
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{localappdata}\Programs\{#MyAppName}"; Check: IsAdminInstallMode
Type: filesandordirs; Name: "{userprograms}\{#MyAppName}"; Check: IsAdminInstallMode
Type: files; Name: "{userdesktop}\{#MyAppName}.lnk"; Check: IsAdminInstallMode

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\{{6F1C1E2B-6C62-4B9B-9B9A-D2C1A1C10007}_is1"; Flags: deletekey; Check: IsAdminInstallMode

[Run]
; обычная установка: галочка «Запустить ClipTool» в конце
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser
; обновление из программы (тихая установка): запускаем сразу без вопросов
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: WizardSilent

; понятное сообщение вместо «Отказано в доступе (ошибка 5)», если в режиме «Только для меня»
; выбрали папку внутри Program Files
[CustomMessages]
russian.NeedAllUsersForPF=Папка «%1» находится в Program Files.%n%nВ Program Files можно установить только вариант «Для всех пользователей компьютера»: у установки «Только для меня» нет права записывать туда файлы.%n%nВыберите другую папку или закройте установщик и запустите его заново, выбрав «Для всех пользователей».
english.NeedAllUsersForPF=The folder "%1" is inside Program Files.%n%nProgram Files requires the "For all users of this PC" option. "Just for me" has no permission to write there.%n%nPick another folder, or close Setup and run it again choosing "For all users".

[Code]
var
  LastInstallPercent: Integer;
  ProgressFile: String;

procedure InitializeWizard;
begin
  LastInstallPercent := -1;
  ProgressFile := ExtractFilePath(ExpandConstant('{srcexe}')) + 'ClipTool-progress.txt';
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
var
  Percent: Integer;
begin
  if (MaxProgress > 0) and FileExists(ProgressFile) then
  begin
    Percent := Round(CurProgress * 100.0 / MaxProgress);
    if Percent <> LastInstallPercent then
    begin
      LastInstallPercent := Percent;
      SaveStringToFile(ProgressFile, IntToStr(Percent), False);
    end;
  end;
end;

function IsInsideProgramFiles(const Dir: String): Boolean;
var
  D: String;
begin
  D := Lowercase(AddBackslash(Dir));
  Result := (Pos(Lowercase(AddBackslash(ExpandConstant('{commonpf}'))), D) = 1) or
            (Pos(Lowercase(AddBackslash(ExpandConstant('{commonpf32}'))), D) = 1);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (not IsAdminInstallMode) and IsInsideProgramFiles(WizardDirValue) then
  begin
    MsgBox(FmtMessage(CustomMessage('NeedAllUsersForPF'), [WizardDirValue]), mbError, MB_OK);
    Result := False;
  end;
end;
