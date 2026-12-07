; Instalador do Pedido Automático 316 SOMENTE para Windows 7 SP1 x64 (Inno Setup 6).
;
; Antes de compilar, execute neste computador (Windows 10/11, com internet):
;     powershell -ExecutionPolicy Bypass -File instalador\win7\preparar-win7.ps1
; Ele prepara instalador\win7\runtime (Python 3.8.10 + bibliotecas) e
; instalador\win7\pacotes (Tesseract OCR e Visual C++). O Windows 7 instala tudo
; sem internet e sem PowerShell. Detalhes em instalador\win7\LEIA-ME-WIN7.txt.
; O instalador do Windows 10/11 continua sendo instalador\Pedido316.iss.

#define AppName "Pedido Automático 316"
#define AppExe "Pedido Automatico 316.exe"
#define Win7 SourcePath
#define Src SourcePath + "\..\.."
#define AppVersion GetDateTimeString('yyyy.mm.dd', '', '')

#if !FileExists(Src + "\" + AppExe)
  #error "Pedido Automatico 316.exe não está na pasta do aplicativo. Extraia o ZIP de atualização antes de compilar."
#endif
; Configuração, calibração e base de clientes: da pasta onde está o .iss; se ela for
; só o ZIP de atualização (sem config.json), do aplicativo instalado neste computador;
; por último, os padrões de instalador\padrao.
#define Inst GetEnv("LOCALAPPDATA") + "\Programs\Pedido Automatico 316"
#define Padrao SourcePath + "\..\padrao"
#if FileExists(Src + "\config.json")
  #define ConfigDir Src
#elif FileExists(Inst + "\config.json")
  #define ConfigDir Inst
#else
  #define ConfigDir Padrao
#endif
#if FileExists(Src + "\workflow_316.json")
  #define WorkflowDir Src
#elif FileExists(Inst + "\workflow_316.json")
  #define WorkflowDir Inst
#else
  #define WorkflowDir Padrao
#endif
#if DirExists(Src + "\dados")
  #define DadosDir Src + "\dados"
#elif DirExists(Inst + "\dados")
  #define DadosDir Inst + "\dados"
#else
  #define DadosDir ""
#endif
#pragma message "config.json de: " + ConfigDir
#pragma message "workflow_316.json de: " + WorkflowDir
#pragma message "dados de: " + (DadosDir == "" ? "(nenhuma pasta dados encontrada)" : DadosDir)

#if !FileExists(Win7 + "\runtime\python.exe")
  #error "Falta instalador\win7\runtime. Execute instalador\win7\preparar-win7.ps1 antes de compilar."
#endif
#if !FileExists(Win7 + "\pacotes\tesseract-ocr-w64-setup.exe") || !FileExists(Win7 + "\pacotes\vc_redist.x64.exe")
  #error "Faltam os pacotes em instalador\win7\pacotes. Execute instalador\win7\preparar-win7.ps1 antes de compilar."
#endif

[Setup]
AppId={{AAEE1B13-1FAE-4A6F-813C-FAE225BD279A}
AppName={#AppName} (Windows 7)
AppVersion={#AppVersion}
AppVerName={#AppName} (Windows 7) {#AppVersion}
AppPublisher=Pedido Automático 316
; Pasta do usuário: o robô grava logs, histórico e calibração na própria pasta.
DefaultDirName={localappdata}\Programs\Pedido Automatico 316
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir={#SourcePath}\..\saida
OutputBaseFilename=Instalador Pedido Automatico 316 - Windows 7
SetupIconFile={#Src}\windows\robo.ico
UninstallDisplayIcon={app}\windows\robo.ico
UninstallDisplayName={#AppName} (Windows 7)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Somente Windows 7 SP1 (6.1). No Windows 10/11 use o instalador principal.
MinVersion=6.1sp1
OnlyBelowVersion=6.2
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Messages]
; O Inno usa WindowsVersionNotSupported quando OnlyBelowVersion recusa o Windows 10/11.
WindowsVersionNotSupported=Este instalador é somente para Windows 7. Neste computador use o "Instalador Pedido Automatico 316" (Windows 10/11).
WinVersionTooHighError=Este instalador é somente para Windows 7. Neste computador use o "Instalador Pedido Automatico 316" (Windows 10/11).

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#Src}\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Src}\*.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Src}\*.cmd"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#Src}\README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#Src}\SESSAO-WINDOWS.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "{#Src}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Src}\windows\*"; DestDir: "{app}\windows"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Src}\instalador\verificar.py"; DestDir: "{app}\instalador"; Flags: ignoreversion
Source: "{#Win7}\conferir-win7.py"; DestDir: "{app}\instalador\win7"; Flags: ignoreversion
Source: "{#Win7}\LEIA-ME-WIN7.txt"; DestDir: "{app}\instalador\win7"; Flags: ignoreversion skipifsourcedoesntexist
; Configuração e calibração da máquina: só na primeira instalação, preservadas nas seguintes.
Source: "{#ConfigDir}\config.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "{#WorkflowDir}\workflow_316.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
; Python 3.8.10 e bibliotecas preparados por preparar-win7.ps1.
Source: "{#Win7}\runtime\*"; DestDir: "{app}\runtime"; Excludes: "__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs
; Instalados em silêncio ao final, somente se faltarem.
Source: "{#Win7}\pacotes\vc_redist.x64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "{#Win7}\pacotes\tesseract-ocr-w64-setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall
#if DadosDir != ""
; Base de clientes (CNPJ FILIAIS RC.xlsx). Não substitui uma base já existente no destino.
Source: "{#DadosDir}\*"; DestDir: "{app}\dados"; Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs
#endif
#if DirExists(Src + "\exemplos")
Source: "{#Src}\exemplos\*"; DestDir: "{app}\exemplos"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autoprograms}\Verificar instalação do Pedido Automático 316"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s ""{app}\instalador\win7\conferir-win7.py"""; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autoprograms}\Calibrar telas da 316"; Filename: "{app}\Calibrar 316.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"; Tasks: desktopicon

[Run]
; Visual C++ 2015-2019 (inclui o Universal C Runtime do Windows 7). O Windows pede confirmação de administrador.
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; StatusMsg: "Instalando o Visual C++ 2015-2019 (pode pedir confirmação)..."; Flags: shellexec waituntilterminated; Check: NeedsVCRedist
; Tesseract OCR dentro da pasta do aplicativo. /D= deve ser o último argumento, sem aspas.
Filename: "{tmp}\tesseract-ocr-w64-setup.exe"; Parameters: "/S /D={app}\runtime\Tesseract-OCR"; StatusMsg: "Instalando o Tesseract OCR (pode pedir confirmação)..."; Flags: shellexec waituntilterminated; Check: NeedsTesseract
Filename: "{app}\runtime\python.exe"; Parameters: "-E -s ""{app}\instalador\win7\conferir-win7.py"" --silencioso"; WorkingDir: "{app}"; StatusMsg: "Conferindo a instalação..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "Abrir o {#AppName}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\runtime\Tesseract-OCR\tesseract-uninstall.exe"; Parameters: "/S"; Flags: skipifdoesntexist waituntilterminated; RunOnceId: "Tesseract316Win7"

[UninstallDelete]
; Logs, histórico (execucoes), dados e calibração ficam na pasta.
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\instalacao.log"

[Code]
function GetModuleHandle(lpModuleName: String): THandle;
  external 'GetModuleHandleW@kernel32.dll stdcall';
function GetProcAddress(hModule: THandle; lpProcName: AnsiString): THandle;
  external 'GetProcAddress@kernel32.dll stdcall';

function InitializeSetup(): Boolean;
begin
  Result := True;
  // O Python 3.8 exige a atualização KB2533623 (SetDefaultDllDirectories no kernel32).
  if GetProcAddress(GetModuleHandle('kernel32.dll'), 'SetDefaultDllDirectories') = 0 then
  begin
    MsgBox('Este Windows 7 não tem a atualização KB2533623, necessária para o Python do robô.' + #13#10 + #13#10 +
      'Instale as atualizações do Windows Update (ou a KB2533623/KB3063858 do Catálogo do Microsoft Update), ' +
      'reinicie o computador e execute este instalador novamente.', mbCriticalError, MB_OK);
    Result := False;
  end;
end;

function NeedsVCRedist(): Boolean;
begin
  Result := not (FileExists(ExpandConstant('{sys}\vcruntime140_1.dll')) and
                 FileExists(ExpandConstant('{sys}\ucrtbase.dll')));
end;

function NeedsTesseract(): Boolean;
begin
  Result := not FileExists(ExpandConstant('{app}\runtime\Tesseract-OCR\tesseract.exe'));
end;
