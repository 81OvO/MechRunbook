[CmdletBinding()]
param([Parameter(Mandatory)][string]$Interop,[Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot '..\SwCompatibility.ps1')
$dll=Get-SwReleaseInterop -Path $Interop
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$target=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
if(Test-Path -LiteralPath $target){throw 'Choose a new directory'}
$dest=(New-Item -ItemType Directory -Path $target).FullName
$flags=@('/nologo','/platform:x64','/warnaserror','/optimize+','/codepage:65001','/reference:System.Web.Extensions.dll')
& $csc @flags /target:library "/link:$($dll.FullName)" "/out:$dest\Fabrication.dll" "$PSScriptRoot\Plan.cs" "$PSScriptRoot\Builder.cs"
if($LASTEXITCODE -ne 0){throw 'Native library compilation failed'}
& $csc @flags /target:exe "/out:$dest\Check.exe" "$PSScriptRoot\Plan.cs" "$PSScriptRoot\Check.cs"
if($LASTEXITCODE -ne 0){throw 'Offline validator compilation failed'}
