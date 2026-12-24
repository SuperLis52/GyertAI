; Установщик GyertAI (Inno Setup 6).
; Сборка: ISCC.exe installer\GyertAI.iss
; Требуется готовый исполняемый файл dist\GyertAI.exe.

#define AppName "GyertAI"
#define AppVersion "1.0"
#define AppPublisher "Gyert Etc."
#define AppExeName "GyertAI.exe"

; Значок установщика: его делает PyInstaller из assets\logo.png (файл assets\logo.ico).
; Пока логотипа нет — сборка идёт со значком по умолчанию.
#define LogoIcon "..\assets\logo.ico"

[Setup]
AppId={{8F3C1E2A-4B77-4C1E-9E3D-0A6B5C7D9F21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://gyertai.onrender.com/about
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=GyertAI-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExeName}
#if FileExists(AddBackslash(SourcePath) + "..\assets\logo.ico")
SetupIconFile={#LogoIcon}
#endif

; Выбор языка интерфейса установщика на первом экране
[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\GyertAI.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Данные пользователя (база памяти, аудио) лежат в %LOCALAPPDATA%\GyertAI
; и при удалении программы намеренно не трогаются.
Type: dirifempty; Name: "{app}"
