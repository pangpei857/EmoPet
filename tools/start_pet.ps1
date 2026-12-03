$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$newExe = Join-Path $project 'dist-current\Momo\Momo.exe'
$oldExe = Join-Path $project 'dist\Momo\Momo.exe'

if (-not (Test-Path -LiteralPath $newExe)) {
    throw "Updated pet executable is missing: $newExe"
}

$oldInstances = @(Get-Process -Name Momo -ErrorAction SilentlyContinue | Where-Object {
    try { [string]::Equals($_.Path, $oldExe, [StringComparison]::OrdinalIgnoreCase) }
    catch { $false }
})
if ($oldInstances.Count -gt 0) {
    # Send the app's own graceful quit command through its local socket.
    Start-Process -FilePath $newExe -ArgumentList '--quit' -WorkingDirectory $project -WindowStyle Hidden -Wait
    foreach ($instance in $oldInstances) {
        try { $instance.WaitForExit(10000) | Out-Null }
        catch { }
    }
    $stillRunning = @(Get-Process -Name Momo -ErrorAction SilentlyContinue | Where-Object {
        try { [string]::Equals($_.Path, $oldExe, [StringComparison]::OrdinalIgnoreCase) }
        catch { $false }
    })
    if ($stillRunning.Count -gt 0) {
        throw 'The previous pet is still running. Exit it from the tray, then retry.'
    }
}

Start-Process -FilePath $newExe -WorkingDirectory $project
