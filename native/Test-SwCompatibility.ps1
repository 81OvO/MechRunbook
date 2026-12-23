[CmdletBinding()]
param([Parameter(Mandatory)][string]$Out,[string]$Interop)
# Metadata fixtures only. Neither a CAD host nor a desktop is needed.
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'SwCompatibility.ps1')
if(Test-Path -LiteralPath $Out){throw 'New test directory required'}
$target=(New-Item -ItemType Directory -Path $Out).FullName
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$exe=Join-Path $target 'SwReleaseCheck.exe'
& $compiler '/nologo' '/platform:x64' '/optimize+' '/warnaserror' '/codepage:65001' '/reference:System.Web.Extensions.dll' '/target:exe' "/out:$exe" "$PSScriptRoot\Job.cs" "$PSScriptRoot\SwRelease.cs" "$PSScriptRoot\SwReleaseCheck.cs"
if($LASTEXITCODE -ne 0){throw 'Release checker compilation failed'}
$name='SolidWorks.Interop.sldworks'
$expectedToken='7c4797c3e4eeac03'
$accepted=0
foreach($row in @(@(31,5,$true),@(32,4,$true),@(32,3,$false),@(28,2,$false),@(33,0,$false))){
    $result=Test-SwInteropRecommendation $name $expectedToken $false $row[0] $row[1]
    if($result -ne $row[2]){throw 'Wrong recommendation for interop identity'}
    $accepted++
}
$rejected=0
foreach($row in @(@('Other',$expectedToken,$false,32,4),@($name,'',$false,32,4),
        @($name,'7c4797c3e4eeac04',$false,32,4),@($name,'0000000000000000',$false,33,1),
        @($name,$expectedToken,$true,32,4),@($name,$expectedToken,$false,0,0))){
    try { $null=Test-SwInteropRecommendation @row } catch { $rejected++;continue }
    throw 'Bad interop identity was accepted'
}
$checked=$null
if($Interop){
    $file=Get-SwReleaseInterop -Path $Interop
    $checked=$file.VersionInfo.FileVersion
}
$data=& $exe
if($LASTEXITCODE -ne 0){throw 'Release checker failed'}
$report=$data|ConvertFrom-Json
[ordered]@{interop_metadata=$checked;interop_fixtures_accepted=$accepted;interop_fixtures_rejected=$rejected;
    executable_fixtures=$report;cad_started=$false;cad_verified=$false}|ConvertTo-Json -Depth 5
