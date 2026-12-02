param([switch]$CompileCheck, [switch]$Bench)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
if (!$Bench) {
    $settings = Get-Content -Raw (Join-Path $root '.local/physical.json') | ConvertFrom-Json
    if (!$CompileCheck -and (!$settings.wifi_ssid -or !$settings.wifi_password)) { throw 'Set wifi_ssid and wifi_password in .local/physical.json first.' }
    $uri = [uri]$settings.backend_url
    $address = [ipaddress]::Parse($uri.Host)
    if ($address.AddressFamily -ne 'InterNetwork' -or $uri.Scheme -ne 'http') {throw 'Use an HTTP LAN IPv4 address.'}
    $header = foreach ($entry in @{WIFI_SSID=$settings.wifi_ssid; WIFI_PASSWORD=$settings.wifi_password; DEVICE_ID=$settings.device_id; DEVICE_TOKEN=$settings.token; BACKEND_HOST=$uri.Host}.GetEnumerator()) {
        '#define ' + $entry.Key + ' ' + (ConvertTo-Json ([string]$entry.Value) -Compress)
    }
    $header += '#define BACKEND_PORT ' + $uri.Port
    [IO.File]::WriteAllLines((Join-Path $root '.local/pico_local.h'), [string[]]$header)
}
$sdkRoot = Join-Path $env:USERPROFILE '.pico-sdk'
$env:PICO_SDK_PATH = Join-Path $sdkRoot 'sdk/2.3.1'
$env:PICO_TOOLCHAIN_PATH = Join-Path $sdkRoot 'toolchain/15_2_Rel1'
$tools = Join-Path $sdkRoot 'cmake/v4.3.4/bin/cmake.exe'
$ninja = Join-Path $sdkRoot 'ninja/v1.13.2/ninja.exe'
$picotool = Join-Path $sdkRoot 'picotool/2.3.1/picotool'
$build = Join-Path $root '.local/firmware'
& $tools -S $PSScriptRoot -B $build -G Ninja "-DCMAKE_MAKE_PROGRAM=$ninja" "-Dpicotool_DIR=$picotool" -DCMAKE_BUILD_TYPE=Release
if ($LASTEXITCODE) {exit $LASTEXITCODE}
$target = if ($Bench) { 'picobricks_bench' } else { 'smartoffice' }
& $tools --build $build --target $target --parallel 6
exit $LASTEXITCODE
