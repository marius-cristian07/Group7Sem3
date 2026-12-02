# Use an SRAM image so resetting the Pico restores its installed firmware.
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    & "$PSScriptRoot/build.ps1" -Bench
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    $sdk = Join-Path $env:USERPROFILE '.pico-sdk'
    $ocd = Join-Path $sdk 'openocd/0.12.0+dev'
    $image = '.local/firmware/picobricks_bench.elf'
    $symbols = & "$sdk/toolchain/15_2_Rel1/bin/arm-none-eabi-nm.exe" $image
    function Address($name) {
        $match = $symbols | Select-String ("^([0-9a-f]+) . " + $name + '$')
        if (!$match) { throw "Missing symbol $name" }
        '0x' + $match.Matches[0].Groups[1].Value
    }
    $stack = Address '__StackTop'
    $entry = Address '_entry_point'
    & "$ocd/openocd.exe" -s "$ocd/scripts" -f interface/cmsis-dap.cfg -f target/rp2040.cfg -c "adapter speed 1000" -c init -c "reset halt" -c "targets rp2040.core0" -c "load_image $image" -c "reg msp $stack" -c "resume $entry" -c shutdown
    exit $LASTEXITCODE
} finally { Pop-Location }
