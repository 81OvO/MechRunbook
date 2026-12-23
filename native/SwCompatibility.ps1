# This result indicates a recommendation only. Invalid identities throw.
function Test-SwInteropRecommendation {
    param(
        [string]$AssemblyName, [string]$PublicKeyToken, [bool]$Prerelease,
        [int]$Major, [int]$Minor
    )
    # This compares declared identity metadata. No signature trust is asserted.
    if (-not [string]::Equals($AssemblyName,'SolidWorks.Interop.sldworks',[StringComparison]::OrdinalIgnoreCase) -or
        -not [string]::Equals($PublicKeyToken,'7c4797c3e4eeac03',[StringComparison]::OrdinalIgnoreCase) -or
        $Major -le 0 -or $Minor -lt 0 -or $Prerelease) {
        throw 'Expected the release SOLIDWORKS interop assembly with its expected public key token and file version'
    }
    return (($Major -eq 31 -and $Minor -eq 5) -or ($Major -eq 32 -and $Minor -eq 4))
}

# Shared by the native builds and by optional private acceptance builds.
# Only read assembly metadata. Let the compiler check the requested API surface.
function Get-SwReleaseInterop {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$Path)
    $file=Get-Item -LiteralPath $Path -ErrorAction Stop
    if ($file -isnot [IO.FileInfo] -or $file.Name -ine 'SolidWorks.Interop.sldworks.dll' -or
        ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'Expected a regular SolidWorks.Interop.sldworks.dll file'
    }
    $id=[Reflection.AssemblyName]::GetAssemblyName($file.FullName)
    $v=$file.VersionInfo
    $key=$id.GetPublicKeyToken()
    $token=if($key){[BitConverter]::ToString($key).Replace('-','')}else{''}
    $preferred=Test-SwInteropRecommendation $id.Name $token $v.IsPreRelease $v.FileMajorPart $v.FileMinorPart
    $label='Recommended releases are SOLIDWORKS 2023 SP5 and 2024 SP4'
    if ($preferred) {
        Write-Verbose "Building with $($v.FileVersion). $label."
    } else {
        Write-Warning "$label. Trying release interop $($v.FileVersion). Validate against the target installation."
    }
    return $file
}
