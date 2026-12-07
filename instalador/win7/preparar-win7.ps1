<#
  Prepara os componentes do instalador para Windows 7 SP1 x64.

  Execute NESTE computador (Windows 10/11, com internet), na pasta do aplicativo:
      powershell -ExecutionPolicy Bypass -File instalador\win7\preparar-win7.ps1

  Cria:
  - instalador\win7\runtime\  Python 3.8.10 x64 (último oficial para Windows 7) com as
                              bibliotecas de requirements-win7.txt;
  - instalador\win7\pacotes\  Tesseract OCR e Visual C++ 2015-2019 x64, instalados em
                              silêncio no Windows 7 (sem internet).
  Depois compile instalador\win7\Pedido316-Win7.iss no Inno Setup.
#>
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Here = $PSScriptRoot
$App = Split-Path -Parent (Split-Path -Parent $Here)
$Runtime = Join-Path $Here 'runtime'
$Packages = Join-Path $Here 'pacotes'
$Python = Join-Path $Runtime 'python.exe'
$PythonVersion = '3.8.10'
$TesseractUrl = 'https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe'
# Canal do Visual Studio 2019 (14.29): a última família que declara suporte ao Windows 7 SP1.
$VcRedistUrl = 'https://aka.ms/vs/16/release/vc_redist.x64.exe'

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }

function Download($url, $target) {
    if (Test-Path $target) { Write-Host "Já baixado: $target"; return }
    Write-Host "Baixando $url"
    Invoke-WebRequest -Uri $url -OutFile "$target.part" -UseBasicParsing
    Move-Item "$target.part" $target -Force
}

New-Item -ItemType Directory -Force -Path $Packages | Out-Null

Step "Python $PythonVersion para Windows 7 em $Runtime"
if (Test-Path $Runtime) {
    Write-Host 'Removendo o runtime anterior do Windows 7.'
    Remove-Item -Recurse -Force $Runtime
}
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
# Extração administrativa (msiexec /a): copia os arquivos sem instalar o Python neste computador.
foreach ($part in 'core', 'exe', 'lib', 'tcltk') {
    $msi = Join-Path $Packages "python-$PythonVersion-$part.msi"
    Download "https://www.python.org/ftp/python/$PythonVersion/amd64/$part.msi" $msi
    $process = Start-Process msiexec.exe -ArgumentList @('/a', "`"$msi`"", '/qn', "TARGETDIR=`"$Runtime`"") -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "msiexec /a $part.msi terminou com código $($process.ExitCode)." }
}
Get-ChildItem -Path $Runtime -Filter '*.msi' | Remove-Item -Force
if (-not (Test-Path $Python)) { throw 'python.exe não foi extraído.' }

Step 'Bibliotecas (requirements-win7.txt)'
& $Python -E -s -m ensurepip --default-pip
if ($LASTEXITCODE -ne 0) { throw 'O pip não pôde ser instalado no runtime do Windows 7.' }
# Somente pacotes binários prontos: nada é compilado neste computador.
& $Python -E -s -m pip install --disable-pip-version-check --no-warn-script-location --only-binary=:all: `
    -r (Join-Path $Here 'requirements-win7.txt')
if ($LASTEXITCODE -ne 0) { throw 'A instalação das bibliotecas falhou.' }
Get-ChildItem -Path $Runtime -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force

Step 'Pacotes instalados no Windows 7 sem internet'
Download $TesseractUrl (Join-Path $Packages 'tesseract-ocr-w64-setup.exe')
Download $VcRedistUrl (Join-Path $Packages 'vc_redist.x64.exe')

Step 'Conferência do runtime'
$env:TCL_LIBRARY = Join-Path $Runtime 'tcl\tcl8.6'
$env:TK_LIBRARY = Join-Path $Runtime 'tcl\tk8.6'
& $Python -E -s -c "import sys, PIL, openpyxl, pdfplumber, pypdfium2, win32gui, psutil, comtypes, tkinter; tkinter.Tcl(); print('Python', sys.version.split()[0], '- bibliotecas ok')"
if ($LASTEXITCODE -ne 0) { throw 'O runtime do Windows 7 não importou todas as bibliotecas.' }

Write-Host ''
Write-Host 'Pronto. Agora abra instalador\win7\Pedido316-Win7.iss no Inno Setup e clique em Compile.' -ForegroundColor Green
