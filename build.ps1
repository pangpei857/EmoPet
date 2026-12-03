$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$petPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $petPython)) { throw 'Create .venv and install requirements-dev.txt first.' }
& $petPython -m PyInstaller --noconfirm --distpath dist-current --workpath build-current Momo.spec
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
Write-Output 'Ready: dist-current/Momo/Momo.exe. Share the whole Momo folder.'

