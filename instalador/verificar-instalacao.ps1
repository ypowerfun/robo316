<#
  Verifica e instala as dependências do Pedido Automático 316 nesta pasta.

  - Python 3.12 x64 com tkinter em runtime\ (extraído dos pacotes oficiais do python.org,
    sem alterar outros Pythons do computador);
  - bibliotecas do requirements (openpyxl, pdfplumber, pypdfium2, Pillow, pywin32, psutil, comtypes);
  - Tesseract OCR com o idioma do config.json (instala em runtime\Tesseract-OCR se não houver).

  Pode ser executado quantas vezes quiser: só baixa e instala o que estiver faltando.
  Uso: botão direito > Executar com o PowerShell, o atalho "Verificar instalação" ou
       powershell -ExecutionPolicy Bypass -File instalador\verificar-instalacao.ps1
#>
param([switch]$Instalador)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$App = Split-Path -Parent $PSScriptRoot
$Runtime = Join-Path $App 'runtime'
$Python = Join-Path $Runtime 'python.exe'
$Checker = Join-Path $PSScriptRoot 'verificar.py'
$Temp = Join-Path $env:TEMP 'PedidoAutomatico316'
$PythonVersion = '3.12.10'
$TesseractUrl = 'https://github.com/UB-Mannheim/tesseract/releases/download/v5.4.0.20240606/tesseract-ocr-w64-setup-5.4.0.20240606.exe'
$Title = 'Pedido Automático 316'

New-Item -ItemType Directory -Force -Path $Temp | Out-Null
try { Start-Transcript -Path (Join-Path $App 'instalacao.log') -Append | Out-Null } catch { }

function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }

function Show($text, $icon) {
    # 64 = informação, 48 = aviso, 16 = erro.
    try { (New-Object -ComObject WScript.Shell).Popup($text, 0, $Title, $icon) | Out-Null } catch { Write-Host $text }
}

function Download($url, $name) {
    $target = Join-Path $Temp $name
    if (Test-Path $target) { return $target }
    Write-Host "Baixando $url"
    try {
        Invoke-WebRequest -Uri $url -OutFile "$target.part" -UseBasicParsing -ErrorAction Stop
    } catch {
        throw "Não foi possível baixar $url. Confira a conexão com a internet ou o proxy. ($($_.Exception.Message))"
    }
    Move-Item "$target.part" $target -Force
    return $target
}

function Check {
    if (-not (Test-Path $Python)) { return $null }
    $env:TCL_LIBRARY = Join-Path $Runtime 'tcl\tcl8.6'
    $env:TK_LIBRARY = Join-Path $Runtime 'tcl\tk8.6'
    $output = & $Python -E -s $Checker 2>$null | Out-String
    $line = ($output.Trim() -split "`r?`n")[-1]
    try { return $line | ConvertFrom-Json } catch { Write-Host $output; return $null }
}

function Install-Python {
    Step "Instalando Python $PythonVersion em $Runtime"
    $keep = @()
    if (Test-Path $Runtime) {
        $old = "$Runtime.anterior-" + (Get-Date -Format 'yyyyMMddHHmmss')
        Rename-Item -Path $Runtime -NewName (Split-Path -Leaf $old)
        Write-Host "Runtime anterior preservado em $old"
        foreach ($item in 'Tesseract-OCR', 'tessdata') {
            if (Test-Path (Join-Path $old $item)) { $keep += ,@((Join-Path $old $item), $item) }
        }
    }
    New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
    # Extração administrativa (msiexec /a): copia os arquivos sem registrar o Python no Windows.
    foreach ($part in 'core', 'exe', 'lib', 'tcltk') {
        $msi = Download "https://www.python.org/ftp/python/$PythonVersion/amd64/$part.msi" "$part-$PythonVersion.msi"
        $process = Start-Process msiexec.exe -ArgumentList @('/a', "`"$msi`"", '/qn', "TARGETDIR=`"$Runtime`"") -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "msiexec /a $part.msi terminou com código $($process.ExitCode)." }
    }
    Get-ChildItem -Path $Runtime -Filter '*.msi' | Remove-Item -Force
    foreach ($pair in $keep) { Move-Item -Path $pair[0] -Destination (Join-Path $Runtime $pair[1]) -Force }
    & $Python -E -s -m ensurepip --upgrade --default-pip
    if ($LASTEXITCODE -ne 0) { throw 'O pip não pôde ser instalado no runtime.' }
}

function Install-Packages($packages) {
    Step ('Instalando bibliotecas: ' + ($packages -join ', '))
    & $Python -E -s -m pip --version *> $null
    if ($LASTEXITCODE -ne 0) { & $Python -E -s -m ensurepip --upgrade --default-pip }
    & $Python -E -s -m pip install --disable-pip-version-check --no-warn-script-location @packages
    if ($LASTEXITCODE -ne 0) { throw 'A instalação das bibliotecas pelo pip falhou. Veja instalacao.log.' }
}

function Install-Tesseract {
    $destination = Join-Path $Runtime 'Tesseract-OCR'
    Step "Instalando Tesseract OCR em $destination"
    $setup = Download $TesseractUrl 'tesseract-ocr-w64-setup.exe'
    # Instalador NSIS: /S silencioso; /D= deve ser o último argumento, sem aspas.
    $process = Start-Process -FilePath $setup -ArgumentList @('/S', "/D=$destination") -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "O instalador do Tesseract terminou com código $($process.ExitCode)." }
}

try {
    Step "Verificando $App"
    $report = Check
    $needPython = ($null -eq $report) -or ($report.python -notlike '3.12.*') -or ($report.tkinter -ne 'ok')
    if ($needPython) {
        Install-Python
        $report = Check
        if ($null -eq $report) { throw 'O Python instalado não executou o verificador.' }
    } else {
        Write-Host "Python $($report.python): ok"
    }
    if ($report.pacotes_faltando.Count -gt 0) {
        Install-Packages $report.pacotes_faltando
        $report = Check
    } else {
        Write-Host 'Bibliotecas: ok'
    }
    if (-not ($report.ocr -like 'ok*')) {
        Write-Host "OCR: $($report.ocr)"
        Install-Tesseract
        $report = Check
    } else {
        Write-Host "OCR: $($report.ocr)"
    }

    Step 'Escala de exibição do AppController'
    # Com o Windows em 125%/150%, o AppController passa a mostrar a 316 em 100%, como no computador calibrado.
    & $Python -E -s (Join-Path $App 'escala_windows.py')

    Step 'Resultado'
    $warnings = @($report.avisos)
    foreach ($warning in $warnings) { Write-Host "Aviso: $warning" -ForegroundColor Yellow }
    if ($report.completo) {
        Write-Host 'Tudo pronto. Abra "Pedido Automatico 316".' -ForegroundColor Green
        $text = "Instalação verificada: Python $($report.python), bibliotecas e OCR prontos."
        if ($warnings.Count) { $text += "`n`nAtenção:`n" + ($warnings -join "`n") }
        if (-not $Instalador -or $warnings.Count) { Show $text $(if ($warnings.Count) { 48 } else { 64 }) }
        $code = 0
    } else {
        $missing = @()
        if ($report.pacotes_faltando.Count) { $missing += 'Bibliotecas: ' + ($report.pacotes_faltando -join ', ') }
        if ($report.tkinter -ne 'ok') { $missing += "tkinter: $($report.tkinter)" }
        if (-not ($report.ocr -like 'ok*')) { $missing += "OCR: $($report.ocr)" }
        throw ("Ainda falta:`n" + ($missing -join "`n"))
    }
} catch {
    Write-Host $_ -ForegroundColor Red
    Show ("Não foi possível concluir a instalação das dependências.`n`n$_`n`nO detalhe fica em instalacao.log, na pasta do aplicativo. " +
          'Depois de corrigir (internet, proxy ou permissão), use o atalho "Verificar instalação".') 16
    $code = 1
} finally {
    try { Stop-Transcript | Out-Null } catch { }
}
exit $code
