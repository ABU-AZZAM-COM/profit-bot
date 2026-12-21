# Starts the bot, the personal MTProto account and the dashboard detached from
# the current shell, so they keep running after this window or session closes.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\run_detached.ps1
#
# Stop it later with:
#   Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
#     Where-Object { $_.CommandLine -match 'run_all|bot_adapter|pyrogram_client' } |
#     ForEach-Object { Stop-Process -Id $_.ProcessId }

$ErrorActionPreference = 'Stop'

$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDir = Join-Path $base 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

# السجلات تُكتب بترميز UTF-8 حتى تظهر الرسائل العربية سليمة.
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $logDir "run-$stamp.out.log"
$err = Join-Path $logDir "run-$stamp.err.log"

$process = Start-Process `
    -FilePath 'python' `
    -ArgumentList 'run_all.py' `
    -WorkingDirectory $base `
    -RedirectStandardOutput $out `
    -RedirectStandardError $err `
    -WindowStyle Hidden `
    -PassThru

Start-Sleep -Seconds 6

Write-Host "Started PID $($process.Id)"
Write-Host "stdout: $out"
Write-Host "stderr: $err"

if ($process.HasExited) {
    Write-Host "The service exited early. Check the stderr log above." -ForegroundColor Red
} else {
    Write-Host "Dashboard: http://127.0.0.1:8000" -ForegroundColor Green
}
