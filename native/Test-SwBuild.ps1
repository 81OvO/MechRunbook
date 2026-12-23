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
$example=Join-Path $root 'examples\sw\mates\cam_train'
$recipe=& $cli sw mate-compose "$example\discover.json" --plan "$example\plan.json" --intent "$example\intent.json" --out "$dir\cres"
if($LASTEXITCODE -ne 0){throw "Cam composition failed. $recipe"}
$assembly=$recipe|ConvertFrom-Json
if($assembly.status -ne 'COMPOSED' -or $assembly.diagnosis.instantaneous_dof -ne 1){throw 'Wrong cam mobility'}
$curve=& $cli sw mate-cam-cycle "$dir\cres\request.json" --intent "$example\intent.json" --mate Follower --samples 72
if($LASTEXITCODE -ne 0){throw "Cam cycle failed. $curve"}
$cycle=$curve|ConvertFrom-Json
if($cycle.curve.Count -ne 73 -or [Math]::Abs($cycle.stroke_mm-8.1072851046) -gt 0.000001 -or
   $cycle.cad_started -ne $false){throw 'Wrong cam travel'}
$preparedCam=& $cli sw mate-prepare "$dir\cres\request.json" --out "$dir\cam"
if($LASTEXITCODE -ne 0){throw "Cam staging failed. $preparedCam"}
$checkedCam=& "$dir\mates\MateCheck.exe" --simulate "$dir\cam\job.json" --expect-dof 1
if($LASTEXITCODE -ne 0){throw "Cam simulation failed. $checkedCam"}
$cam=$checkedCam|ConvertFrom-Json
if($cam.status -ne 'VALIDATED' -or $cam.mates -ne 25 -or $cam.instances -ne 12 -or
   $cam.job_sha256 -ne ($preparedCam|ConvertFrom-Json).job_sha256 -or $cam.cad_started -ne $false -or
   $cam.offline_checks -notcontains 'cam_order' -or $cam.offline_checks -notcontains 'cam_alignment'){
    throw 'Incomplete offline cam checks'
}
# Exercise independent shaft projections and both contact phases. All
# processes in this check are the Python CLI and the offline validator.
$example=Join-Path $root 'examples\sw\mates\radial_train'
$radialRaw=& $cli sw mate-compose "$example\discover.json" --plan "$example\plan.json" --intent "$example\intent.json" --out "$dir\radial-design"
if($LASTEXITCODE -ne 0){throw "Radial composition failed. $radialRaw"}
$radialDesign=$radialRaw|ConvertFrom-Json
if($radialDesign.status -ne 'COMPOSED' -or $radialDesign.diagnosis.instantaneous_dof -ne 1){
    throw 'Unexpected crossed-axis assembly mobility'
}
$preparedRadial=& $cli sw mate-prepare "$dir\radial-design\request.json" --out "$dir\radial"
if($LASTEXITCODE -ne 0){throw "Radial staging failed. $preparedRadial"}
$checkedRadial=& "$dir\mates\MateCheck.exe" --simulate "$dir\radial\job.json" --expect-dof 1
if($LASTEXITCODE -ne 0){throw "Radial simulation failed. $checkedRadial"}
$radial=$checkedRadial|ConvertFrom-Json
if($radial.status -ne 'VALIDATED' -or $radial.mates -ne 30 -or $radial.instances -ne 14 -or
   $radial.job_sha256 -ne ($preparedRadial|ConvertFrom-Json).job_sha256 -or $radial.cad_started -ne $false -or
   $radial.offline_checks -notcontains 'cam_path_split' -or $radial.offline_checks -notcontains 'cam_path_missing' -or
   $radial.offline_checks -notcontains 'worm_reverse' -or $radial.offline_checks -notcontains 'worm_ratio' -or
   $radial.offline_checks -notcontains 'worm_order'){
    throw 'Incomplete radial or crossed-axis checks'
}
$slopes=foreach($id in 'Follower1','Follower2'){
    $run=& $cli sw mate-cam-cycle "$dir\radial-design\request.json" --intent "$example\intent.json" --mate $id --samples 72
    if($LASTEXITCODE -ne 0){throw "Radial cycle failed. $run"}
    $profile=$run|ConvertFrom-Json
    if($profile.curve.Count -ne 73 -or [Math]::Abs($profile.stroke_mm-6) -gt 0.00001 -or
        $profile.cad_started -ne $false){throw 'Unexpected cam stroke'}
    $profile.curve[0].slope_mm_per_rad
}
if($slopes[0] -le 0 -or [Math]::Abs($slopes[1]) -gt 1e-6){throw 'Expected rise and dwell'}
$train=& $cli sw mate-train-cycle "$dir\radial-design\request.json" --intent "$example\intent.json" --mate Follower1 --samples 72 --reverse
if($LASTEXITCODE -ne 0){throw "Train check failed. $train"}
$motion=$train|ConvertFrom-Json
if($motion.curve.Count -ne 73 -or [Math]::Abs($motion.input_turns+30) -gt 1e-8 -or
   [Math]::Abs($motion.curve[18].Roller1_mm-3) -gt 1e-6 -or
   [Math]::Abs($motion.curve[-1].Output_deg-360) -gt 1e-6 -or $motion.cad_started -ne $false){
    throw 'Unexpected synchronized shaft and roller response'
}
$report=[ordered]@{
    train_reverse_input_turns=$motion.input_turns
    radial_train=$radial
    radial_slopes_mm_per_rad=$slopes
    cam=$cam
    cam_stroke_mm=$cycle.stroke_mm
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
