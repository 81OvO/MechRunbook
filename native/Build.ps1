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
    $dll = Get-Item -LiteralPath $Interop
    $v = $dll.VersionInfo
    if ($dll.Name -ne 'SolidWorks.Interop.sldworks.dll' -or $v.FileMajorPart -ne 31 -or $v.FileMinorPart -ne 5 -or $v.FileBuildPart -ne 0 -or $v.IsPreRelease) {
        throw 'Expected SOLIDWORKS 2023 SP5 release interop'
    }
}
if (Test-Path -LiteralPath $Out) { throw 'New build directory required' }
$dest = (New-Item -ItemType Directory -Path $Out).FullName
$argsCommon = @('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll')
& $compiler @argsCommon '/target:exe' "/out:$dest\SwJob.exe" "$PSScriptRoot\Job.cs" "$PSScriptRoot\Validate.cs"
if ($LASTEXITCODE -ne 0) { throw 'Validator compilation failed' }
if (-not $ValidatorOnly) {
    & $compiler @argsCommon '/target:library' "/link:$($dll.FullName)" "/out:$dest\SwWorker.dll" "$PSScriptRoot\Job.cs" "$PSScriptRoot\Worker.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Worker compilation failed' }
}
& "$dest\SwJob.exe" --self-test
if ($LASTEXITCODE -ne 0) { throw 'Validator tests failed' }
