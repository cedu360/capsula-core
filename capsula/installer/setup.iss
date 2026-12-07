; ============================================================
; Inno Setup Script — Capsula Nó (Windows Installer)
; ============================================================
; Pré-requisitos antes de compilar:
;   1. capsula-node.exe gerado pelo PyInstaller em ..\dist\capsula-node.exe
;   2. nssm.exe (64-bit) copiado para esta pasta: installer\nssm.exe
;      Download: https://nssm.cc/release/nssm-2.24.zip  (nssm-2.24\win64\nssm.exe)
; ============================================================

#define AppName      "Capsula No"
#define AppNamePT    "Capsula Nó"
#define AppVersion   "1.0.0"
#define AppPublisher "CapsuleOS"
#define AppURL       "https://github.com/cedu360/capsula-core"
#define ServiceName  "CapsulaNó"
#define ExeName      "capsula-node.exe"
#define NssmExe      "nssm.exe"

[Setup]
; Identificação única do instalador — NÃO altere após publicar v1
AppId={{A7F3C2D1-8E4B-4F5A-9C6D-2B1E3F4A5D6C}
AppName={#AppNamePT}
AppVersion={#AppVersion}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\CapsulaNó
DefaultGroupName={#AppNamePT}
DisableProgramGroupPage=yes
; Pede elevação (necessário para instalar serviço Windows)
PrivilegesRequired=admin
OutputDir=..\dist\installer
OutputBaseFilename=CapsulaNó-Setup-v{#AppVersion}
; Compressão máxima
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; Ícone do instalador (descomente se tiver capsula.ico)
; SetupIconFile=capsula.ico
LicenseFile=
; Linguagem padrão
ShowLanguageDialog=no

[Languages]
Name: "portuguese"; MessagesFile: "compiler:Languages\Portuguese.isl"

[CustomMessages]
portuguese.InstallingService=Registrando Capsula Nó como serviço do Windows...
portuguese.StartingService=Iniciando serviço Capsula Nó...
portuguese.StoppingService=Parando serviço Capsula Nó...
portuguese.RemovingService=Removendo serviço Capsula Nó...

[Tasks]
Name: "desktopicon"; Description: "Criar ícone na Área de Trabalho"; GroupDescription: "Ícones adicionais:"; Flags: unchecked

[Files]
; Executável principal (gerado pelo PyInstaller)
Source: "..\dist\{#ExeName}"; DestDir: "{app}"; Flags: ignoreversion

; NSSM — gerenciador de serviços Windows
Source: "{#NssmExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Atalho no menu Iniciar
Name: "{group}\Capsula Nó - Status"; Filename: "{app}\{#ExeName}"; Parameters: "status"; Comment: "Ver status do node Capsula"
Name: "{group}\Desinstalar Capsula Nó"; Filename: "{uninstallexe}"

; Atalho na área de trabalho (opcional)
Name: "{autodesktop}\Capsula Nó"; Filename: "{app}\{#ExeName}"; Parameters: "status"; Tasks: desktopicon

[Run]
; ── Passo 1: Inicializa identidade do node (gera node_id em %USERPROFILE%\.capsula\)
Filename: "{app}\{#ExeName}"; Parameters: "init"; \
    StatusMsg: "Inicializando identidade do node..."; \
    Flags: runhidden waitproguntilcontains; \
    RunOnceId: "InitNode"

; ── Passo 2: Registra como serviço Windows via NSSM
Filename: "{app}\{#NssmExe}"; Parameters: "install ""{#ServiceName}"" ""{app}\{#ExeName}"""; \
    StatusMsg: "Registrando serviço Windows..."; \
    Flags: runhidden waitproguntilcontains; \
    RunOnceId: "NssmInstall"

; ── Passo 3: Define parâmetros do serviço
Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" AppParameters ""start"""; \
    Flags: runhidden waitproguntilcontains

Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" AppDirectory ""{app}"""; \
    Flags: runhidden waitproguntilcontains

; ── Passo 4: Configura para iniciar automaticamente no boot
Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" Start SERVICE_AUTO_START"; \
    Flags: runhidden waitproguntilcontains

; ── Passo 5: Configura restart automático em caso de falha (30s)
Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" AppRestartDelay 30000"; \
    Flags: runhidden waitproguntilcontains

; ── Passo 6: Redireciona stdout/stderr para log
Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" AppStdout ""{userappdata}\CapsulaNó\node.log"""; \
    Flags: runhidden waitproguntilcontains

Filename: "{app}\{#NssmExe}"; Parameters: "set ""{#ServiceName}"" AppStderr ""{userappdata}\CapsulaNó\node-error.log"""; \
    Flags: runhidden waitproguntilcontains

; ── Passo 7: Inicia o serviço
Filename: "{app}\{#NssmExe}"; Parameters: "start ""{#ServiceName}"""; \
    StatusMsg: "Iniciando Capsula Nó..."; \
    Flags: runhidden waitproguntilcontains

[UninstallRun]
; ── Desinstalação: para e remove o serviço antes de deletar arquivos
Filename: "{app}\{#NssmExe}"; Parameters: "stop ""{#ServiceName}"""; \
    Flags: runhidden waitproguntilcontains; \
    RunOnceId: "NssmStop"

Filename: "{app}\{#NssmExe}"; Parameters: "remove ""{#ServiceName}"" confirm"; \
    Flags: runhidden waitproguntilcontains; \
    RunOnceId: "NssmRemove"

[UninstallDelete]
; Remove os arquivos de log gerados pelo serviço
Type: filesandordirs; Name: "{userappdata}\CapsulaNó"

[Code]
// ---------------------------------------------------------------------------
// Verifica se o serviço já existe antes de instalar (evita duplicata)
// ---------------------------------------------------------------------------
function ServiceExists(ServiceName: string): Boolean;
var
  ResultCode: Integer;
begin
  Result := False;
  Exec(ExpandConstant('{app}\nssm.exe'), 'status "' + ServiceName + '"',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := (ResultCode = 0);
end;

// ---------------------------------------------------------------------------
// Mensagem de conclusão personalizada
// ---------------------------------------------------------------------------
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo,
  MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result :=
    'Capsula Nó será instalado e iniciado como serviço do Windows.' + NewLine +
    NewLine +
    MemoDirInfo + NewLine +
    NewLine +
    'Após a instalação:' + NewLine +
    Space + '• O serviço "' + '{#ServiceName}' + '" estará ativo e visível em services.msc' + NewLine +
    Space + '• O node registrará automaticamente em a rede de teste' + NewLine +
    Space + '• O serviço reinicia automaticamente com o Windows' + NewLine +
    NewLine +
    'Log de execução: %APPDATA%\CapsulaNó\node.log';
end;
