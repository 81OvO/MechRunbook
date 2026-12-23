[CmdletBinding()]
param([Parameter(Mandatory)][string]$Out,[switch]$Test)
$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) { throw 'Requires the x64 .NET Framework C# compiler' }
if (Test-Path -LiteralPath $Out) { throw 'Choose a new output directory' }
$dest = (New-Item -ItemType Directory -Path $Out).FullName
$flags = @('/nologo','/platform:x64','/warnaserror','/optimize+','/codepage:65001',
    '/reference:System.Xml.Linq.dll','/reference:System.Runtime.Serialization.dll')
$src = @("$PSScriptRoot\Definition.cs","$PSScriptRoot\Native.cs","$PSScriptRoot\Session.cs")
& $compiler @flags /target:library "/out:$dest\MechRunbook.Controls.dll" @src
if ($LASTEXITCODE -ne 0) { throw 'Controls build failed' }
if ($Test) {
    & $compiler @flags /target:exe "/out:$dest\Contract.exe" @src "$PSScriptRoot\Contract.cs"
    if ($LASTEXITCODE -ne 0) { throw 'Contract build failed' }
    & "$dest\Contract.exe" "$PSScriptRoot\..\..\examples\adams\controls" $dest
    if ($LASTEXITCODE -ne 0) { throw 'Controls offline contract failed' }
}
