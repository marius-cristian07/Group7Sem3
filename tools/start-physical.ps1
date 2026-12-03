$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$profile = Join-Path $project '.local/physical.json'
$python = Join-Path $project '.local/usb-venv/Scripts/python.exe'
$environment = Join-Path $project '.env'

if (!(Test-Path $environment) -or !(Test-Path $profile) -or !(Test-Path $python)) {
    throw 'Complete the one-time physical Pico setup in README.md first.'
}

$configuredMode = 'physical'
foreach ($line in Get-Content $environment) {
    if ($line -match '^PICO_MODE=(.*)$') { $configuredMode = $Matches[1] }
}
$mode = if ($env:PICO_MODE) { $env:PICO_MODE } else { $configuredMode }
if ($mode -ne 'physical') {
    throw 'Select the physical Pico with python tools/configure.py --pico-mode physical.'
}

Push-Location $project
try {
    docker compose up -d --build --wait
    if ($LASTEXITCODE) { throw 'Docker Compose could not start SmartOffice. Check that Docker Desktop is running.' }

    $publishedPort = docker compose port frontend 5173
    if ($LASTEXITCODE -or $publishedPort -notmatch ':(\d+)$') {
        throw 'Could not determine the dashboard port.'
    }
    $dashboard = "http://localhost:$($Matches[1])"
    Write-Host "SmartOffice dashboard: $dashboard"

    $bridge = Get-CimInstance Win32_Process -Filter "name = 'python.exe'" |
        Where-Object { $_.CommandLine -like '*usb_bridge.py*' } |
        Select-Object -First 1
    if ($bridge) {
        Write-Host 'A USB bridge is already running. It will reconnect when the Pico is plugged in.'
        return
    }

    $statusText = docker compose exec -T backend python -m src.device_admin status picobricks
    if ($LASTEXITCODE) { throw 'The physical Pico is not provisioned. Follow the one-time setup in README.md.' }

    Write-Host 'Starting the USB bridge. Leave this terminal open while using the Pico.'
    Write-Host 'If the Pico is disconnected, the bridge waits and reconnects when it returns.'
    & $python (Join-Path $project 'tools/usb_bridge.py')
    if ($LASTEXITCODE) { throw 'The USB bridge exited with an error.' }
} finally {
    Pop-Location
}
