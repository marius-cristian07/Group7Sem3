$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$project = 'smartoffice-tests-' + [guid]::NewGuid().ToString('N')
$compose = @('compose', '-f', 'compose.yaml', '--env-file', '.env', '-p', $project)
$settings = @{
    PICO_MODE = 'mock'
    BACKEND_PORT = '127.0.0.1:0'
    FRONTEND_PORT = '127.0.0.1:0'
    SIMULATOR_BASE_URL = 'http://simulator:8000/api/v2/'
}
$previous = @{}
$passed = [System.Collections.Generic.List[string]]::new()
$started = $false

function Check($label, $command, [string[]]$arguments) {
    Write-Host "`nRunning $label"
    & $command @arguments
    if ($LASTEXITCODE -ne 0) { throw "$label exited with code $LASTEXITCODE" }
    $passed.Add($label)
}

function ComposeCheck($label, [string[]]$arguments) {
    Check $label 'docker' ($compose + $arguments)
}

Push-Location $root
try {
    foreach ($key in $settings.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $settings[$key])
    }
    Write-Host "Test project: $project"
    Check 'Docker connection' 'docker' @('info', '--format', '{{.ServerVersion}}')
    Check 'Local configuration' 'python' @('tools/configure.py')
    $venv = Join-Path $root '.local/usb-venv'
    $python = Join-Path $venv 'Scripts/python.exe'
    if (!(Test-Path -LiteralPath $python)) {
        Check 'Python environment' 'python' @('-m', 'venv', $venv)
    }
    Check 'USB test dependency' $python @('-m', 'pip', 'install', '--disable-pip-version-check', 'pyserial==3.5')
    Check 'USB bridge tests' $python @('-m', 'unittest', 'discover', '-s', 'tests/usb')
    ComposeCheck 'Compose configuration' @('config', '--quiet')
    $started = $true
    ComposeCheck 'Test containers' @('up', '-d', '--build', '--wait', '--wait-timeout', '120', 'database', 'simulator', 'backend', 'frontend')
    $backend = @('exec', '-T', 'backend')
    $frontend = @('exec', '-T', 'frontend')
    ComposeCheck 'Demo accounts' ($backend + 'python', 'seed_demo.py')
    ComposeCheck 'Database revision' ($backend + 'alembic', 'current')
    ComposeCheck 'Database schema' ($backend + 'alembic', 'check')
    ComposeCheck 'Backend tests' ($backend + 'python', '-m', 'pytest', '-q', 'tests')
    ComposeCheck 'Copy integration suite' @('cp', 'tests/integration', 'backend:/tmp/integration')
    ComposeCheck 'Copy mock Pico' @('cp', 'tools/mock-pico/main.py', 'backend:/tmp/integration/mock_pico.py')
    ComposeCheck 'Integration tests' ($backend + 'python', '-m', 'pytest', '-q', '/tmp/integration')
    ComposeCheck 'Frontend build' ($frontend + 'npm', 'run', 'build')
    ComposeCheck 'Frontend tests' ($frontend + 'npm', 'test', '--', '--run')
    ComposeCheck 'Remove test project' @('down', '--volumes', '--rmi', 'local')
    $started = $false
    Write-Host "`nPASS: All SmartOffice CI checks passed." -ForegroundColor Green
} catch {
    Write-Host "`nFAIL: $_" -ForegroundColor Red
    if ($passed.Count) { Write-Host "Passed: $($passed -join ', ')" }
    if ($started) {
        Write-Host "Inspect: docker compose -f compose.yaml -p $project logs"
        Write-Host "Clean up: docker compose -f compose.yaml -p $project down --volumes --rmi local"
    }
    exit 1
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key])
    }
    Pop-Location
}
