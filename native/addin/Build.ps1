[CmdletBinding()]
param([Parameter(Mandatory)][string]$Out,[string]$Interop)
$ErrorActionPreference='Stop'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$flags=@('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll')
if (Test-Path -LiteralPath $Out) {throw 'New build directory required'}
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$wire="$PSScriptRoot\LiveWire.cs"
$server="$PSScriptRoot\LiveServer.cs"
& $compiler @flags '/define:LIVE_FIXTURE' '/target:exe' "/out:$dest\MechLiveFixture.exe" $wire $server "$PSScriptRoot\Fixture.cs"
if ($LASTEXITCODE -ne 0) {throw 'Offline fixture compilation failed'}
if ($Interop) {
    . "$PSScriptRoot\..\SwCompatibility.ps1"
    $dll=Get-SwReleaseInterop -Path $Interop
    $version=[Reflection.AssemblyName]::GetAssemblyName($dll.FullName).Version
    $flags+="/reference:$($dll.FullName)"
    foreach($key in @('swpublished','swconst')) {
        $file=Get-Item -LiteralPath (Join-Path $dll.DirectoryName "SolidWorks.Interop.$key.dll")
        $id=[Reflection.AssemblyName]::GetAssemblyName($file.FullName)
        if ($id.Name -ine "SolidWorks.Interop.$key" -or $id.Version -ne $version -or
            $file.VersionInfo.IsPreRelease -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Inconsistent $key interop identity"
        }
        $flags+="/reference:$($file.FullName)"
    }
    $shared=@(Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File |
        Where-Object { $_.Name -match '^(Cad|Copy)' } | ForEach-Object { $_.FullName })
    & $compiler @flags '/target:library' "/out:$dest\MechRunbook.Addin.dll" $wire $server "$PSScriptRoot\Addin.cs" @shared
    if ($LASTEXITCODE -ne 0) {throw 'Add-in compilation failed'}
    & $compiler @flags '/target:exe' "/out:$dest\MechLiveExternal.exe" $wire "$PSScriptRoot\External.cs" @shared
    if ($LASTEXITCODE -ne 0) {throw 'Comparison controller compilation failed'}
}
