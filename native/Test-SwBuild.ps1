[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$App,
    [Parameter(Mandatory)][string]$Out
)
# Offline only. Compile the five native targets against one selected installation.
# Execute the metadata checker and the two offline validators only.
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Out){throw 'Choose a new local build directory'}
$root=Split-Path $PSScriptRoot -Parent
$cli=Join-Path $root 'MechRunbook.ps1'
$raw=& $cli sw probe --app $App
if($LASTEXITCODE -ne 0){throw "Unable to inspect the requested executable. $raw"}
$probe=$raw|ConvertFrom-Json
$row=$probe.candidates[0]
if($probe.candidates.Count -ne 1 -or !$row.executable_found -or !$row.interop_found -or
    !$row.year -or !$row.interop_year -or $row.error){throw 'Expected a readable executable and its api\redist interop library'}
if(!$row.metadata_match){throw 'Executable and bundled interop must have matching year and service pack for this paired check'}
if(!$row.exact_version_match){Write-Warning 'Executable and interop have different full versions. See the build report.'}
$exe=(Get-Item -LiteralPath $App).FullName
$interop=Join-Path (Split-Path $exe -Parent) 'api\redist\SolidWorks.Interop.sldworks.dll'
$dir=(New-Item -ItemType Directory -Path $Out).FullName
$meta=& "$PSScriptRoot\Test-SwCompatibility.ps1" -Out "$dir\metadata" -Interop $interop
$identity=& "$dir\metadata\SwReleaseCheck.exe" --image $exe
if($LASTEXITCODE -ne 0){throw 'Unexpected executable identity'}
$base=& "$PSScriptRoot\Build.ps1" -Out "$dir\base" -Interop $interop
& "$PSScriptRoot\BuildLab.ps1" -Out "$dir\lab" -Interop $interop
foreach($name in 'mates','motion','linkage'){
    & "$PSScriptRoot\$name\Build.ps1" -Out "$dir\$name" -Interop $interop
}
$prepared=& $cli sw mate-prepare "$root\examples\sw\mates\rocker.json" --out "$dir\rocker"
if($LASTEXITCODE -ne 0){throw "Offline assembly preparation failed. $prepared"}
$result=& "$dir\mates\MateCheck.exe" --simulate "$dir\rocker\job.json" --expect-dof 1
if($LASTEXITCODE -ne 0){throw "Offline assembly simulation failed. $result"}
$simulated=$result|ConvertFrom-Json
$tested=$base|ConvertFrom-Json
if($tested.status -ne 'TESTED' -or $simulated.status -ne 'VALIDATED' -or
   $simulated.cad_started -ne $false -or $simulated.mates -ne 7){throw 'Incomplete offline checks'}
# Also exercise the same generic composition pipeline used by the CLI.
$example=Join-Path $root 'examples\sw\mates\transmission'
$composed=& $cli sw mate-compose "$example\discover.json" --plan "$example\plan.json" --intent "$example\intent.json" --out "$dir\design"
if($LASTEXITCODE -ne 0){throw "Transmission composition failed. $composed"}
$design=$composed|ConvertFrom-Json
if($design.status -ne 'COMPOSED' -or $design.diagnosis.instantaneous_dof -ne 1){throw 'Unexpected design mobility'}
$staged=& $cli sw mate-prepare "$dir\design\request.json" --out "$dir\transmission"
if($LASTEXITCODE -ne 0){throw "Transmission preparation failed. $staged"}
$data=& "$dir\mates\MateCheck.exe" --simulate "$dir\transmission\job.json" --expect-dof 1
if($LASTEXITCODE -ne 0){throw "Transmission simulation failed. $data"}
$rack=$data|ConvertFrom-Json
if($rack.status -ne 'VALIDATED' -or $rack.mates -ne 12 -or $rack.instances -ne 6 -or
   $rack.job_sha256 -ne ($staged|ConvertFrom-Json).job_sha256 -or $rack.cad_started -ne $false -or
   $rack.offline_checks -notcontains 'rack_reverse' -or $rack.offline_checks -notcontains 'lost_lock'){
    throw 'Incomplete offline transmission checks'
}
$report=[ordered]@{
    transmission=$rack
    status='OFFLINE_BUILD_OK';version=$probe.version;file_version=$row.file_version
    year=$row.year;service_pack=$row.service_pack;recommended=$row.recommended
    interop_version=$row.interop_version;exact_version_match=$row.exact_version_match
    image_metadata=($identity|ConvertFrom-Json);checks=($meta|ConvertFrom-Json)
    builds=@('base','lab','mates','motion','linkage');self_test=$tested;sample=$simulated
    cad_started=$false;cad_verified=$false;client_drag_verified=$false;engineering_release=$false
}
$json=$report|ConvertTo-Json -Depth 12
[IO.File]::WriteAllText((Join-Path $dir 'offline-build.json'),$json)
$json
