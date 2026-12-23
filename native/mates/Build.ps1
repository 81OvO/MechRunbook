[CmdletBinding()]
param([Parameter(Mandatory)][string] $Out, [string] $Interop)
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$root=Split-Path $PSScriptRoot -Parent
$flags=@('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll')
if ($Interop) {
    $dll=Get-Item -LiteralPath $Interop
    $v=$dll.VersionInfo
    if ($dll.Name -ne 'SolidWorks.Interop.sldworks.dll' -or $v.FileMajorPart -ne 31 -or $v.FileMinorPart -ne 5 -or $v.FileBuildPart -ne 0 -or $v.IsPreRelease) {
        throw 'Expected SOLIDWORKS 2023 SP5 release interop'
    }
}
if (Test-Path -LiteralPath $Out) { throw 'New build directory required' }
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$core=@("$root\Job.cs","$PSScriptRoot\Contract.cs","$PSScriptRoot\Geometry.cs","$PSScriptRoot\Recipe.cs","$PSScriptRoot\AssemblyRun.cs")
& $compiler @flags '/target:exe' "/out:$dest\MateCheck.exe" @core "$PSScriptRoot\Check.cs" "$PSScriptRoot\Simulation.cs"
if ($LASTEXITCODE -ne 0) { throw 'Offline compilation failed' }
if ($Interop) {
    $port=@(Get-ChildItem -LiteralPath $PSScriptRoot -Filter 'SwAssembly*.cs' -File | ForEach-Object { $_.FullName })
    & $compiler @flags '/target:exe' '/define:MATES' '/reference:System.Management.dll' "/link:$($dll.FullName)" "/out:$dest\MateLab.exe" @core @port "$PSScriptRoot\MateWorker.cs" "$root\Lab.cs" "$root\Worker.cs" "$root\LabIsolation.cs" "$root\IsolationTest.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Native assembly host compilation failed' }
}
