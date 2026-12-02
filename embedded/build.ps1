param([switch]$Bench)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
if (!$Bench) {
    $settings = Get-Content -Raw (Join-Path $root '.local/physical.json') | ConvertFrom-Json
    if ($settings.device_id -cnotmatch '^[A-Za-z0-9]{1,64}$') { throw 'Provision the physical device ID first.' }
    $header = '#define DEVICE_ID "' + $settings.device_id + '"'
    [IO.File]::WriteAllText((Join-Path $root '.local/pico_local.h'), $header)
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
