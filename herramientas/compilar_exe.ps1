# Genera ejecutable\SimuladorUSDT.exe a partir del paquete simulador (PyInstaller, un solo archivo).
# Uso, desde la carpeta del proyecto:
#   powershell -ExecutionPolicy Bypass -File herramientas\compilar_exe.ps1
# Los archivos temporales de compilación van a %TEMP%\simulador_build y se borran al final.
$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
$tmp = Join-Path $env:TEMP "simulador_build"
Set-Location $raiz

python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Instalando PyInstaller (solo se necesita para compilar)..."
    python -m pip install --user --disable-pip-version-check pyinstaller
}

python -m PyInstaller --noconfirm --clean --onefile --windowed --name SimuladorUSDT `
    --paths $raiz --distpath (Join-Path $raiz "ejecutable") --workpath $tmp --specpath $tmp `
    (Join-Path $raiz "simulador\__main__.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló." }

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
Get-ChildItem -Path $raiz -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Write-Host "Listo: ejecutable\SimuladorUSDT.exe"
