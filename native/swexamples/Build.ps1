[CmdletBinding()]
param([Parameter(Mandatory)][string]$Interop,[Parameter(Mandatory)][string]$Out,[switch]$Simulation)
$ErrorActionPreference='Stop'
$native=Join-Path $PSScriptRoot '..'
. "$native\SwCompatibility.ps1"
$dll=Get-SwReleaseInterop -Path $Interop
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if(Test-Path -LiteralPath ([IO.Path]::GetFullPath($Out))){throw 'new build directory required'}
$dest=(New-Item -ItemType Directory -Path ([IO.Path]::GetFullPath($Out))).FullName
$flags=@('/nologo','/platform:x64','/warnaserror','/optimize+','/codepage:65001','/target:exe','/reference:System.Web.Extensions.dll')
# Reuse the existing release implementation. Expose its Job membership check
# solely to retain a second independent exit-code observer in this supervisor.
$iso=[IO.File]::ReadAllText((Join-Path $native 'LabIsolation.cs')).Replace('        void Membership(IntPtr process){','        internal void Membership(IntPtr process){')
$iso=$iso.Replace('!process.HasExited','ExitWatch.Running(process)').Replace('!owned.HasExited','ExitWatch.Running(owned)')
if($iso.Contains('.HasExited')){throw 'Unexpected isolation exit checks'}
[IO.File]::WriteAllText((Join-Path $dest 'LabIsolation.local.cs'),$iso,[Text.UTF8Encoding]::new($false))
if($Simulation){
    # Resolve locally. Never redistribute vendor libraries with source.
    $cos=Get-Item -LiteralPath (Join-Path $dll.DirectoryName 'SolidWorks.Interop.cosworks.dll')
    $id=[Reflection.AssemblyName]::GetAssemblyName($cos.FullName)
    if($id.Name -ne 'SolidWorks.Interop.cosworks' -or $id.Version.Major -ne $dll.VersionInfo.FileMajorPart -or
       $id.Version.Minor -ne $dll.VersionInfo.FileMinorPart -or $cos.VersionInfo.IsPreRelease -or
       ($cos.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'Matching release Simulation interop required'}
    $flags+=@('/define:SIMULATION',"/reference:$($cos.FullName)")
    Copy-Item -LiteralPath $cos.FullName -Destination $dest
}
$axisSources=@(Get-ChildItem -LiteralPath $PSScriptRoot -File -Filter 'Axis*.cs' | Sort-Object Name | ForEach-Object { $_.FullName })
& $compiler @flags "/out:$dest\ExampleLab.exe" "/link:$($dll.FullName)" "$native\Job.cs" "$native\SwRelease.cs" "$dest\LabIsolation.local.cs" "$PSScriptRoot\ExampleLab.cs" "$native\addin\lab\ExitWatch.cs" "$PSScriptRoot\ExampleModels.cs" "$PSScriptRoot\Transmission.cs" "$PSScriptRoot\Drawing.cs" @axisSources
if($LASTEXITCODE -ne 0){throw 'Host compilation failed'}
