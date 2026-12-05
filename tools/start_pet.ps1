param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$packages = @('dist-current\Momo\Momo.exe','dist\Momo\Momo.exe') | ForEach-Object { Join-Path $project $_ }
$python = Join-Path $project '.venv\Scripts\pythonw.exe'
$main = Join-Path $project 'main.py'
if ((Test-Path -LiteralPath $python) -and (Test-Path -LiteralPath $main)) {
    $target = $python
    $arguments = @('"' + $main + '"')
} else {
    $target = $packages | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $target) { throw 'Install the project virtual environment or build Momo first.' }
    $arguments = @()
}
if ($CheckOnly) { Write-Output $target; return }

$old = @(Get-Process -Name Momo -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -in $packages -and $_.Path -ne $target
})
if ($old.Count) {
    $quit = @($arguments) + '--quit'
    Start-Process $target -ArgumentList $quit -WorkingDirectory $project -WindowStyle Hidden -Wait
    foreach ($instance in $old) {
        if (-not $instance.WaitForExit(10000)) { throw 'Exit the previous Momo from the tray and retry.' }
    }
}
$options = @{ FilePath=$target; WorkingDirectory=$project }
if ($arguments.Count) { $options.ArgumentList=$arguments }
Start-Process @options
