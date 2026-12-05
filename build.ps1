param([switch]$Release)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$petPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $petPython)) { throw 'Create .venv and install requirements-dev.txt first.' }
& $petPython -m PyInstaller --noconfirm --distpath dist-current --workpath build-current Momo.spec
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
Write-Output 'Ready: dist-current/Momo/Momo.exe.'
if ($Release) {
    $compiler = @((Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
        Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
    if (-not $compiler) { throw 'Install Inno Setup 6.5+ to compile installer.iss.' }
    New-Item -ItemType Directory -Path release -Force | Out-Null
    & $compiler installer.iss
    if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
    & tar.exe -acf release/MomoStudyPet-Portable-win64.zip -C dist-current Momo
    if ($LASTEXITCODE -ne 0) { throw 'Portable ZIP creation failed.' }
}
