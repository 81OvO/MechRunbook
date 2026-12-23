[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Out,
    [Parameter(Mandatory)][string] $Interop
)
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
. (Join-Path $PSScriptRoot 'SwCompatibility.ps1')
$dll=Get-SwReleaseInterop -Path $Interop
if (Test-Path -LiteralPath $Out) { throw 'New build directory required' }
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$flags=@('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll','/reference:System.Management.dll')
& $compiler @flags '/target:exe' "/link:$($dll.FullName)" "/out:$dest\SwLab.exe" "$PSScriptRoot\Job.cs" "$PSScriptRoot\SwRelease.cs" "$PSScriptRoot\Worker.cs" "$PSScriptRoot\LabIsolation.cs" "$PSScriptRoot\Lab.cs" "$PSScriptRoot\IsolationTest.cs"
if ($LASTEXITCODE -ne 0) { throw 'Lab host compilation failed' }
