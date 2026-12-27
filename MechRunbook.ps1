# Windows PowerShell 5.1 and PowerShell 7. Uses only existing Python installations.
# The working directory stays with the caller. No profile or global settings are changed.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$OutputEncoding = [Text.UTF8Encoding]::new($false)
# powershell.exe 5.1 -File rejects a bare '-' before invoking the script.
$cliArgs = @($args | ForEach-Object { if ($_ -ceq '--stdin') { '-' } else { $_ } })
$pipeInput = $MyInvocation.ExpectingInput

try {
    if ($env:MECHRUNBOOK_PYTHON) {
        $candidates = @($env:MECHRUNBOOK_PYTHON)
    } else {
        $candidates = @(Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notlike '*\Microsoft\WindowsApps\python.exe' } |
            ForEach-Object { $_.Source })
        if (Get-Command Get-AppxPackage -ErrorAction SilentlyContinue) {
            $candidates += @(Get-AppxPackage -Name 'OpenAI.CodexPrimaryRuntime*' -ErrorAction SilentlyContinue |
                ForEach-Object { Join-Path $_.InstallLocation 'dependencies\python\python.exe' })
        }
    }
    $interpreter = $null
    foreach ($candidate in $candidates) {
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        $pythonPath = (Get-Item -LiteralPath $candidate).FullName
        if ([IO.Path]::GetFileName($pythonPath) -notmatch '^python(?:3(?:\.\d+)?)?\.exe$') { continue }
        & $pythonPath -I -B -S -c 'import sys;sys.exit(0 if sys.version_info >= (3,12) else 1)' 2>$null
        if ($LASTEXITCODE -eq 0) {
            $interpreter = $pythonPath
            break
        }
    }
    if (-not $interpreter) {
        throw 'Python 3.12+ is required. Set MECHRUNBOOK_PYTHON to a trusted Python executable.'
    }
    $bootstrap = "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('mechrunbook',run_name='__main__')"
    # Only a caller-selected, trusted dependency directory for geometry.
    if ($cliArgs.Count -and $cliArgs[0] -cin @('contact','assembly','design','machine','solid','drawing','process','sheets','diagnose','turning','blind','featuretree','sketchsolve','shapeops','driveparts','gearbox','fabrication','remodel','assemblies','shopprints','modelcheck','seat') -and $env:MECHRUNBOOK_OCP) {
        $bootstrap = "import os,sys;d=os.environ['MECHRUNBOOK_OCP'];sys.path.append(d) if os.path.isabs(d) and os.path.isdir(d) else sys.exit('Use an absolute MECHRUNBOOK_OCP directory');" + $bootstrap
    }
    # Only opt in to an explicitly supplied dependency folder for the numerical solvers.
    if ($cliArgs.Count -ge 2 -and $env:MECHRUNBOOK_NUMPY -and (
        ($cliArgs[0] -cin @('spatial','multibody','machine','design') -and $cliArgs[1] -cin @('solve','run','verify')) -or
        ($cliArgs[0] -ceq 'sketchsolve' -and $cliArgs[1] -cin @('solve','build','verify')))) {
        if ($env:MECHRUNBOOK_NUMPY -notmatch '^(?:[A-Za-z]:[\\/]|[\\/]{2})' -or
            -not (Test-Path -LiteralPath $env:MECHRUNBOOK_NUMPY -PathType Container)) {
            throw 'Set MECHRUNBOOK_NUMPY to an absolute directory containing the numpy package.'
        }
        $bootstrap = "import os,sys;sys.path.append(os.environ['MECHRUNBOOK_NUMPY']);" + $bootstrap
    }
    if ($cliArgs.Count -and $cliArgs[0] -cin @('fem3d','machine','design','bolster','connection') -and $env:MECHRUNBOOK_FEM3D) {
        $bootstrap = "import os,sys;ds=os.environ['MECHRUNBOOK_FEM3D'].split(os.pathsep);sys.path.extend(ds) if all(os.path.isabs(d) and os.path.isdir(d) for d in ds) else sys.exit('Use absolute MECHRUNBOOK_FEM3D directories');" + $bootstrap
    }
    if ($pipeInput) {
        $input | & $interpreter -I -B -S -X utf8 -c $bootstrap $PSScriptRoot @cliArgs
    } else {
        & $interpreter -I -B -S -X utf8 -c $bootstrap $PSScriptRoot @cliArgs
    }
    exit $LASTEXITCODE
} catch {
    $tool = if ($cliArgs.Count) { $cliArgs[0] } else { $null }
    [ordered]@{tool=$tool; status='ERROR'; error=@{type='LauncherError'; message=$_.Exception.Message}} |
        ConvertTo-Json -Depth 4 -Compress
    exit 2
}
