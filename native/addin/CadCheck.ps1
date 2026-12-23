[CmdletBinding()]
param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'
if (Test-Path -LiteralPath $Out) {throw 'New output directory required'}
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $compiler /nologo /warnaserror /codepage:65001 /target:exe /platform:x64 /reference:System.Web.Extensions.dll "/out:$dest\CadCheck.exe" "$PSScriptRoot\CadContract.cs" "$PSScriptRoot\CadFaceKey.cs" "$PSScriptRoot\CopyPlan.cs" "$PSScriptRoot\offline\CadCheck.cs"
if ($LASTEXITCODE -ne 0) { throw 'Contract test compilation failed' }
& "$dest\CadCheck.exe" "$dest\fixture"
if ($LASTEXITCODE -ne 0) { throw 'Offline contract tests failed' }
