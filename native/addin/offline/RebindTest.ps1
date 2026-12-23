param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Out){throw 'new folder required'}
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$d=Split-Path -Parent $PSScriptRoot
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /optimize+ /warnaserror /r:System.Web.Extensions.dll /target:exe "/out:$dest\RebindTest.exe" "$PSScriptRoot\RebindTest.cs" "$d\RebindPolicy.cs" "$d\LiveWire.cs" "$d\CadContract.cs"
if ($LASTEXITCODE -ne 0) {throw 'compile failed'}
& "$dest\RebindTest.exe" | Tee-Object -FilePath "$dest\results.json"
if ($LASTEXITCODE -ne 0) {throw 'test failed'}
