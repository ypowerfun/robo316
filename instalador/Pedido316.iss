; Instalador do Pedido Automático 316 (Inno Setup 6).
;
; Compile este arquivo na pasta do aplicativo que já funciona (onde estão
; "Pedido Automatico 316.exe", runtime\ e dados\): o instalador leva junto o que
; existir nessa pasta. Na outra máquina, ao final da instalação, o verificador
; confere Python, bibliotecas e OCR e baixa somente o que estiver faltando.
; Detalhes em instalador\LEIA-ME.txt.

#define AppName "Pedido Automático 316"
#define AppExe "Pedido Automatico 316.exe"
#define Src SourcePath + "\.."
#define AppVersion GetDateTimeString('yyyy.mm.dd', '', '')

#if !FileExists(Src + "\" + AppExe)
  #error "Pedido Automatico 316.exe não está na pasta do aplicativo. Extraia o ZIP de atualização antes de compilar."
#endif

[Setup]
AppId={{309773D3-E901-471A-81B2-C1E4D9210B3A}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Pedido Automático 316
; Pasta do usuário: o robô grava logs, histórico e calibração na própria pasta.
DefaultDirName={localappdata}\Programs\Pedido Automatico 316
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir={#SourcePath}\saida
OutputBaseFilename=Instalador Pedido Automatico 316
SetupIconFile={#Src}\windows\robo.ico
UninstallDisplayIcon={app}\windows\robo.ico
UninstallDisplayName={#AppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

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
Source: "{#Src}\instalador\verificar-instalacao.ps1"; DestDir: "{app}\instalador"; Flags: ignoreversion
Source: "{#Src}\instalador\LEIA-ME.txt"; DestDir: "{app}\instalador"; Flags: ignoreversion skipifsourcedoesntexist
; Configuração e calibração da máquina: só na primeira instalação, preservadas nas seguintes.
Source: "{#Src}\config.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "{#Src}\workflow_316.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
#if DirExists(Src + "\runtime")
; Python, bibliotecas e OCR já prontos nesta máquina: a outra máquina não precisa baixar nada.
Source: "{#Src}\runtime\*"; DestDir: "{app}\runtime"; Excludes: "__pycache__"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
#if DirExists(Src + "\dados")
; Base de clientes (CNPJ FILIAIS RC.xlsx). Não substitui uma base já existente no destino.
Source: "{#Src}\dados\*"; DestDir: "{app}\dados"; Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs
#endif
#if DirExists(Src + "\exemplos")
Source: "{#Src}\exemplos\*"; DestDir: "{app}\exemplos"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autoprograms}\Verificar instalação do Pedido Automático 316"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\instalador\verificar-instalacao.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autoprograms}\Calibrar telas da 316"; Filename: "{app}\Calibrar 316.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\windows\robo.ico"; Tasks: desktopicon

[Run]
; Confere e instala o que faltar (Python 3.12, bibliotecas, Tesseract OCR).
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\instalador\verificar-instalacao.ps1"" -Instalador"; WorkingDir: "{app}"; StatusMsg: "Verificando e instalando as dependências (pode levar alguns minutos)..."; Flags: waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "Abrir o {#AppName}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; Tesseract instalado pelo verificador dentro de runtime\.
Filename: "{app}\runtime\Tesseract-OCR\tesseract-uninstall.exe"; Parameters: "/S"; Flags: skipifdoesntexist waituntilterminated; RunOnceId: "Tesseract316"

[UninstallDelete]
; Logs, histórico (execucoes), dados e calibração ficam na pasta.
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{app}\instalacao.log"
