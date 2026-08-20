# Gera o executavel do Hardware Monitor Overlay.
#   .\build.ps1            -> dist\HardwareMonitor\HardwareMonitor.exe  (padrao)
#   .\build.ps1 -OneFile   -> dist\HardwareMonitor.exe  (arquivo unico)
#
# O padrao e a pasta (onedir) de proposito: o modo arquivo unico se
# autoextrai em %TEMP% a cada abertura, padrao que antivirus e anti-cheats
# costumam olhar torto, alem de atrasar a inicializacao com o Windows.
param([switch]$OneFile)

# O pip e o PyInstaller escrevem em stderr mesmo quando dao certo; no
# PowerShell 5.1 isso viraria erro fatal. Conferimos o codigo de saida.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

function Invoke-Step($Descricao, [scriptblock]$Bloco) {
    Write-Host $Descricao -ForegroundColor Cyan
    & $Bloco
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falhou: $Descricao (codigo $LASTEXITCODE)" -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Criando ambiente virtual..." -ForegroundColor Cyan
    python -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"

Invoke-Step "Instalando dependencias..." { & $py -m pip install -r requirements.txt --quiet }
Invoke-Step "Gerando icone..." { & $py tools\make_icon.py }

if (Test-Path ".\build") { Remove-Item ".\build" -Recurse -Force -ErrorAction SilentlyContinue }

# O PyInstaller apaga a pasta de saida antes de gravar, e observadores de
# arquivo (IDE, indexador) costumam segurar um handle em .\dist e fazer isso
# falhar. Entao empacotamos no %TEMP% e espelhamos para .\dist depois -
# escrever dentro de uma pasta existente funciona mesmo com ela sendo vigiada.
$distTmp = Join-Path $env:TEMP "hm_dist"
Remove-Item $distTmp -Recurse -Force -ErrorAction SilentlyContinue

$env:HM_ONEDIR = if ($OneFile) { "0" } else { "1" }
Invoke-Step "Empacotando (HM_ONEDIR=$env:HM_ONEDIR)..." {
    & $py -m PyInstaller HardwareMonitor.spec --noconfirm --clean --distpath $distTmp
}

Write-Host "Copiando para .\dist..." -ForegroundColor Cyan
if ($OneFile) {
    New-Item -ItemType Directory -Path ".\dist" -Force | Out-Null
    Copy-Item "$distTmp\HardwareMonitor.exe" ".\dist\HardwareMonitor.exe" -Force
} else {
    robocopy "$distTmp\HardwareMonitor" ".\dist\HardwareMonitor" /MIR /NJH /NJS /NP /NDL /NFL | Out-Null
    if ($LASTEXITCODE -ge 8) { Write-Host "robocopy falhou ($LASTEXITCODE)" -ForegroundColor Red; exit 1 }
    $global:LASTEXITCODE = 0
}
Remove-Item $distTmp -Recurse -Force -ErrorAction SilentlyContinue

$exe = if ($OneFile) { ".\dist\HardwareMonitor.exe" } else { ".\dist\HardwareMonitor\HardwareMonitor.exe" }
if (Test-Path $exe) {
    $size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
    Write-Host "`nPronto: $((Resolve-Path $exe).Path)  ($size MB)" -ForegroundColor Green
    Write-Host "Marque 'Iniciar com o Windows' no menu da bandeja para subir junto com o sistema."
} else {
    Write-Error "O executavel nao foi gerado."
}
