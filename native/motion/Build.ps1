[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Out,
    [string] $Interop,
    [switch] $SimulatorOnly
)
$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not $SimulatorOnly) {
    if (-not $Interop) {throw 'Specify -Interop or -SimulatorOnly'}
    . (Join-Path $PSScriptRoot '..\SwCompatibility.ps1')
    $sdk=Get-SwReleaseInterop -Path $Interop
}
if (Test-Path -LiteralPath $Out) {throw 'Choose a fresh build directory'}
$target = (New-Item -ItemType Directory -Path $Out).FullName
$common = @('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001',
    '/reference:System.Web.Extensions.dll','/reference:System.Numerics.dll')
$sources = @("$PSScriptRoot\Canonical.cs","$PSScriptRoot\Plan.cs")
& $compiler @common '/target:exe' "/out:$target\MatePreview.exe" @sources "$PSScriptRoot\Preview.cs"
if ($LASTEXITCODE -ne 0) {throw 'Simulator compilation failed'}
if (-not $SimulatorOnly) {
    & $compiler @common '/target:library' "/link:$($sdk.FullName)" "/out:$target\MotionMates.dll" @sources "$PSScriptRoot\MotionMates.cs"
    if ($LASTEXITCODE -ne 0) {throw 'Mate library compilation failed'}
}
