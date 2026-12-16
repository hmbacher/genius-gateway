# Builds and runs the host-side unit tests (needs a C++17 compiler: MSVC via vcvars64.bat, or g++/clang on PATH),
# then the test of the acoustic decoder (needs Node.js).
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $out = Join-Path $env:TEMP 'genius-native-tests'
    New-Item -ItemType Directory -Force $out | Out-Null
    $failed = $false
    # test -> the sources of src/ it needs besides the headers
    $tests = [ordered]@{ 'test_tree' = @(); 'test_packets' = @('GeniusPacket.cpp'); 'test_status' = @(); 'test_survey' = @() }
    foreach ($name in $tests.Keys) {
        $sources = @("$name.cpp") + @($tests[$name] | ForEach-Object { "../../src/$_" })
        if (Get-Command g++ -ErrorAction SilentlyContinue) {
            g++ -std=c++17 -Wall -Wextra -I ../../src @sources -o "$out/$name.exe"
        } else {
            $vc = Get-ChildItem "C:\Program Files*\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvars64.bat" -ErrorAction SilentlyContinue | Select-Object -First 1
            if (-not $vc) { throw 'No C++ compiler found (install MSVC build tools or g++).' }
            $src = ($sources | ForEach-Object { $_.Replace('/', '\') }) -join ' '
            cmd /c "`"$($vc.FullName)`" >nul && cl /nologo /std:c++17 /EHsc /W3 /I ..\..\src /Fo:`"$out\\`" /Fe:`"$out\$name.exe`" $src"
        }
        if ($LASTEXITCODE -ne 0) { throw "Build of $name failed." }
        Write-Host "== $name"
        & "$out/$name.exe"
        if ($LASTEXITCODE -ne 0) { $failed = $true }
    }
    Write-Host '== test_acoustic_decoder'
    node --test test_acoustic_decoder.mjs
    if ($LASTEXITCODE -ne 0) { $failed = $true }
    exit ([int]$failed)
} finally { Pop-Location }
