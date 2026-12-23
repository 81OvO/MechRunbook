[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Out,
    [string] $Interop,
    [switch] $ValidatorOnly
)
$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Framework64 csc required' }
if (-not $ValidatorOnly) {
    if (-not $Interop) { throw 'Specify -Interop <SolidWorks.Interop.sldworks.dll> or -ValidatorOnly' }
    . (Join-Path $PSScriptRoot 'SwCompatibility.ps1')
    $dll=Get-SwReleaseInterop -Path $Interop
}
if (Test-Path -LiteralPath $Out) { throw 'New build directory required' }
$dest = (New-Item -ItemType Directory -Path $Out).FullName
$argsCommon = @('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll')
& $compiler @argsCommon '/target:exe' "/out:$dest\SwJob.exe" "$PSScriptRoot\Job.cs" "$PSScriptRoot\Validate.cs"
if ($LASTEXITCODE -ne 0) { throw 'Validator compilation failed' }
if (-not $ValidatorOnly) {
    & $compiler @argsCommon '/target:library' "/link:$($dll.FullName)" "/out:$dest\SwWorker.dll" "$PSScriptRoot\Job.cs" "$PSScriptRoot\SwRelease.cs" "$PSScriptRoot\Worker.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Worker compilation failed' }
}
& "$dest\SwJob.exe" --self-test
if ($LASTEXITCODE -ne 0) { throw 'Validator tests failed' }
