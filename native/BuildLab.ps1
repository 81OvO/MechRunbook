[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Out,
    [Parameter(Mandatory)][string] $Interop
)
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$dll=Get-Item -LiteralPath $Interop
$v=$dll.VersionInfo
if ($dll.Name -ne 'SolidWorks.Interop.sldworks.dll' -or $v.FileMajorPart -ne 31 -or $v.FileMinorPart -ne 5 -or $v.FileBuildPart -ne 0 -or $v.IsPreRelease) {
    throw 'Expected SOLIDWORKS 2023 SP5 release interop'
}
if (Test-Path -LiteralPath $Out) { throw 'New build directory required' }
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$flags=@('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll','/reference:System.Management.dll')
& $compiler @flags '/target:exe' "/link:$($dll.FullName)" "/out:$dest\SwLab.exe" "$PSScriptRoot\Job.cs" "$PSScriptRoot\Worker.cs" "$PSScriptRoot\LabIsolation.cs" "$PSScriptRoot\Lab.cs" "$PSScriptRoot\IsolationTest.cs"
if ($LASTEXITCODE -ne 0) { throw 'Lab host compilation failed' }
