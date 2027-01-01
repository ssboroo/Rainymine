param([switch]$Production, [switch]$Installer)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$version = (python scripts/release_version.py --write-installer).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Release version validation failed' }
if ($Production) {
    python scripts/check_release_readiness.py --production
    if ($LASTEXITCODE -ne 0) { throw 'Production readiness preflight failed' }
}
python scripts/build_native.py
if ($LASTEXITCODE -ne 0) { throw 'Native kernel build failed' }
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
$issuerFiles = Get-ChildItem -LiteralPath 'assets' -Recurse -File -Force |
    Where-Object { $_.Extension -in '.pem', '.pfx', '.p12', '.key', '.rainylic' }
if ($issuerFiles) { throw 'Remove private key and device license files from assets before packaging' }
# Fiona and Rasterio access attr.validators lazily in attrs 26.2.
python -m PyInstaller --noconfirm --clean --windowed --onedir --name Rainymine --icon assets\rainymine.ico --collect-all vtkmodules --collect-data pyproj --collect-data ezdxf --hidden-import vtkmodules.qt.QVTKRenderWindowInteractor --hidden-import pyodbc --hidden-import rainymine_core --collect-submodules scipy.optimize --collect-all pyarrow --collect-all shapely --collect-all manifold3d --collect-all rasterio --collect-all fiona --hidden-import attr.validators --copy-metadata attrs --collect-all jsonschema --collect-all jsonschema_specifications --collect-all laspy --collect-all lazrs --hidden-import shapefile --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 --add-data "examples;examples" --add-data "assets;assets" main.py
if ($LASTEXITCODE -ne 0) { throw 'Executable build failed' }
$expectedRegistry = (Get-FileHash -LiteralPath 'assets\license-public-keys.json' -Algorithm SHA256).Hash
$bundledRegistry = (Get-FileHash -LiteralPath 'dist\Rainymine\_internal\assets\license-public-keys.json' -Algorithm SHA256).Hash
if ($bundledRegistry -ne $expectedRegistry) { throw 'License issuer registry mismatch' }
Write-Host "Bundled public issuer registry SHA256 $bundledRegistry"
& "$PSScriptRoot\sign_windows.ps1" -Path 'dist\Rainymine\Rainymine.exe' -Required:$Production
Copy-Item README.md dist\Rainymine\README.md
Copy-Item native\rainymine_core\vendor\mineflow\LICENSE dist\Rainymine\MINEFLOW-LICENSE.txt
Copy-Item scripts\verify_update.ps1 dist\Rainymine\Verify-Update.ps1
New-Item -ItemType Directory -Path dist\Rainymine\docs,dist\Rainymine\assets -Force | Out-Null
Copy-Item docs\*.md dist\Rainymine\docs
Copy-Item docs\benchmarks dist\Rainymine\docs\benchmarks -Recurse -Force
Copy-Item assets\brandbook-2026.jpg,assets\rainymine-brand.svg,assets\brandmark.png,assets\splash.svg,assets\splash-new.png,assets\splash-background.jpg dist\Rainymine\assets
Copy-Item release dist\Rainymine\release -Recurse -Force
Copy-Item assets\NATIVE-NOTICES.txt dist\Rainymine\NATIVE-NOTICES.txt
Copy-Item assets\AI-NOTICES.txt dist\Rainymine\AI-NOTICES.txt
Copy-Item assets\QWEN_MODEL_LICENSE.txt dist\Rainymine\QWEN_MODEL_LICENSE.txt
Copy-Item assets\LLAMA_CPP_LICENSE.txt dist\Rainymine\LLAMA_CPP_LICENSE.txt
New-Item -ItemType Directory -Path dist\Rainymine\ai -Force | Out-Null
Copy-Item ai\runtime dist\Rainymine\ai\runtime -Recurse -Force
# Reuse the MSVC redistributable DLLs already collected with Python/Qt.
foreach ($crtName in @('vcruntime140.dll','vcruntime140_1.dll','msvcp140.dll','concrt140.dll')) {
    $crt = Get-ChildItem dist\Rainymine\_internal -Recurse -Filter $crtName | Select-Object -First 1
    if ($crt) { Copy-Item $crt.FullName dist\Rainymine\ai\runtime\$crtName -Force }
}
Copy-Item Rainymine-Software.bat dist\Rainymine\Rainymine-Software.bat
if (Test-Path software-rendering) { Copy-Item software-rendering dist\Rainymine\software-rendering -Recurse -Force }
Copy-Item examples dist\Rainymine\examples -Recurse -Force
$proc = Start-Process -FilePath '.\dist\Rainymine\Rainymine.exe' -ArgumentList '--smoke' -PassThru
if (-not $proc.WaitForExit(180000)) { $proc.Kill(); throw 'Packaged app smoke test timed out' }
if ($proc.ExitCode -ne 0) { throw "Packaged app smoke test failed: $($proc.ExitCode)" }
Compress-Archive -Path dist\Rainymine -DestinationPath dist\Rainymine-$version-Windows-x64.zip -Force
Write-Host "Portable package ready: dist\Rainymine-$version-Windows-x64.zip"

if (Test-Path ai\models) {
    Copy-Item ai\models dist\Rainymine\ai\models -Recurse -Force
    Compress-Archive -Path dist\Rainymine -DestinationPath dist\Rainymine-$version-AI-Offline-x64.zip -CompressionLevel Fastest -Force
    Remove-Item dist\Rainymine\ai\models -Recurse -Force
    Write-Host 'Full offline AI portable package ready.'
}

if ($Installer) {
    $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($compiler) { $iscc = $compiler.Source }
    else { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
    if (-not (Test-Path -LiteralPath $iscc)) { throw 'Inno Setup 6 is required to build the installer' }
    & $iscc installer\Rainymine.iss
    if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
    & "$PSScriptRoot\sign_windows.ps1" -Path "dist\Rainymine-$version-Setup-x64.exe" -Required:$Production
    Write-Host "Installer ready: dist\Rainymine-$version-Setup-x64.exe"
}
