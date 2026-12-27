# Offline only. Compile a reviewed, pinned FeatureTree.cs, never load the result.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][ValidatePattern('\A[0-9a-fA-F]{64}\z')][string]$ExpectSha256,
    [Parameter(Mandatory)][string]$Interop,
    [Parameter(Mandatory)][string]$Out
)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot '../../native/SwCompatibility.ps1')

function Resolve-FeatureTreePath {
    param([string]$Name, [switch]$NewDirectory)
    $path=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Name)
    if ($path -notmatch '\A[A-Za-z]:\\' -or $path.Substring(3).Contains(':') -or
        [IO.DriveInfo]::new($path.Substring(0,3)).DriveType -ne [IO.DriveType]::Fixed) {
        throw 'Use a local fixed drive'
    }
    $parent=[IO.Path]::GetDirectoryName($path)
    while ($parent) {
        $entry=Get-Item -LiteralPath $parent -Force
        if ($entry -isnot [IO.DirectoryInfo] -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Plain directories required'
        }
        $parent=[IO.Path]::GetDirectoryName($parent)
    }
    if ($NewDirectory) {
        if (Test-Path -LiteralPath $path) {throw 'Choose a new compilation directory'}
    } else {
        $file=Get-Item -LiteralPath $path -Force
        if ($file -isnot [IO.FileInfo] -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Regular files required'
        }
    }
    return $path
}

$cs=Resolve-FeatureTreePath $Source
if ([IO.Path]::GetFileName($cs) -cne 'FeatureTree.cs') {throw 'Expected FeatureTree.cs'}
$dll=Get-SwReleaseInterop -Path (Resolve-FeatureTreePath $Interop)
$destination=Resolve-FeatureTreePath $Out -NewDirectory
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$output=Join-Path $destination 'FeatureTree.dll'
$stream=[IO.File]::Open($cs,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
try {
    $sha=[Security.Cryptography.SHA256]::Create()
    try {
        $hash=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','').ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
    if ($hash -ne $ExpectSha256) {throw 'FeatureTree.cs SHA-256 mismatch'}
    $null=New-Item -ItemType Directory -Path $destination
    $flags=@('/nologo','/noconfig','/platform:x64','/target:library','/warnaserror','/optimize+',
             '/utf8output','/codepage:65001','/reference:System.dll','/reference:System.Core.dll')
    & $compiler @flags "/link:$($dll.FullName)" "/out:$output" $cs
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $output -PathType Leaf)) {
        throw 'FeatureTree compilation failed'
    }
} finally {
    $stream.Dispose()
}
[ordered]@{status='COMPILED';native_status='NOT_RUN';engineering_release=$false;
           source_sha256=$hash;interop_version=$dll.VersionInfo.FileVersion} | ConvertTo-Json -Compress
