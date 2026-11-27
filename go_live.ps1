# One click for demo day: run the full app on this laptop, open a public HTTPS link to it,
# and point the Firebase site's Login / Register / Owner buttons at that link.
# Run from this folder:  powershell -ExecutionPolicy Bypass -File .\go_live.ps1
# Keep both windows open during the demo. The link works only while this laptop is on.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$cloudflared = Join-Path (Split-Path $root -Parent) "tools\cloudflared.exe"
$log = Join-Path $env:TEMP "bdf-tunnel.log"

# 1. Flask app (skip if it is already running)
$up = $false
try { Invoke-WebRequest http://127.0.0.1:5000/ -UseBasicParsing -TimeoutSec 3 | Out-Null; $up = $true } catch {}
if (-not $up) {
    Write-Host "Starting the website on http://127.0.0.1:5000 ..."
    Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command", "python -m flask --app app run --port 5000 --with-threads"
    for ($i = 0; $i -lt 30 -and -not $up; $i++) {
        Start-Sleep 1
        try { Invoke-WebRequest http://127.0.0.1:5000/ -UseBasicParsing -TimeoutSec 3 | Out-Null; $up = $true } catch {}
    }
    if (-not $up) { throw "The website did not start. Is MySQL running?" }
}

# 2. Public tunnel
Remove-Item $log -ErrorAction SilentlyContinue
Write-Host "Opening the public link ..."
Start-Process $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:5000", "--logfile", $log
$url = $null
for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep 1
    if (Test-Path $log) { $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value } }
}
if (-not $url) { throw "Could not get a tunnel link. Check the internet connection." }

# 3. Rebuild the Firebase pages with that link and deploy
Write-Host "Updating Firebase with $url ..."
$env:FULL_APP_URL = $url
Push-Location $root
python deployment/build_static_showcase.py
firebase deploy --only hosting --config firebase.static.json --project project-a23f6114-7c6a-44cc-a8a --non-interactive
firebase deploy --only hosting --config firebase.default-site.json --project project-a23f6114-7c6a-44cc-a8a --non-interactive
Pop-Location

Write-Host ""
Write-Host "LIVE:  https://blood-donor-finder-mysuru.web.app   (Login opens $url/login)" -ForegroundColor Green
Write-Host "Full app directly:  $url" -ForegroundColor Green
