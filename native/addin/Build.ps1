[CmdletBinding()]
param([Parameter(Mandatory)][string]$Out,[string]$Interop,[switch]$LabExternal)
$ErrorActionPreference='Stop'
if ($LabExternal -and !$Interop) {throw '-LabExternal requires -Interop'}
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$flags=@('/nologo','/platform:x64','/optimize+','/warnaserror','/codepage:65001','/reference:System.Web.Extensions.dll','/reference:System.Windows.Forms.dll')
if (Test-Path -LiteralPath $Out) {throw 'New build directory required'}
$dest=(New-Item -ItemType Directory -Path $Out).FullName
$wire="$PSScriptRoot\LiveWire.cs"
$server="$PSScriptRoot\LiveServer.cs"
& $compiler @flags '/define:LIVE_FIXTURE' '/target:exe' "/out:$dest\MechLiveFixture.exe" $wire $server "$PSScriptRoot\BootLog.cs" "$PSScriptRoot\WakeWindow.cs" "$PSScriptRoot\Fixture.cs"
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

    # Generate full source interfaces from the selected SDK, including
    # unhandled methods. Only the active callbacks forward to EventBinding.
    $sdk=[Reflection.Assembly]::LoadFrom($dll.FullName)
    $cpp=@('using System;','using System.Runtime.InteropServices;','using SolidWorks.Interop.sldworks;','namespace MechRunbook.Live {')
    $manifest=@()
    $map=@{DSldWorksEvents='AppSink';DAssemblyDocEvents='AssemblySink';DPartDocEvents='PartSink'}
    foreach($name in 'DSldWorksEvents','DAssemblyDocEvents','DPartDocEvents'){
        $type=$sdk.GetType("SolidWorks.Interop.sldworks.$name",$true)
        $class=$map[$name]
        $cpp+='    [ComVisible(true),ClassInterface(ClassInterfaceType.None),ComDefaultInterface(typeof('+$name+'))]'
        $cpp+="    public sealed class $class : $name {"
        $cpp+='        readonly EventBinding binding;'
        $cpp+="        internal $class(EventBinding value) { binding=value; }"
        foreach($method in $type.GetMethods()){
            if ($method.ReturnType -ne [int]) {throw 'unexpected callback signature'}
            $i=0
            $params=@(foreach($p in $method.GetParameters()){
                $t=$p.ParameterType
                $mod=''
                if ($t.IsByRef){ $mod='ref '; $t=$t.GetElementType() }
                $mod+$t.FullName+' arg'+($i++)
            })
            $signal='Ignore'
            if($name -eq 'DSldWorksEvents'){
                if($method.Name -eq 'OnIdleNotify'){$signal='Idle'}
                if($method.Name -eq 'ActiveDocChangeNotify'){$signal='Invalidate'}
            } else {
                if($method.Name -in ('RegenNotify','ModifyNotify','ActiveConfigChangeNotify','FileReloadNotify')){$signal='Invalidate'}
                if($method.Name -in ('DestroyNotify','DestroyNotify2')){$signal='Destroy'}
            }
            $body=if($signal -eq 'Ignore'){'return 0;'}else{"return binding.$signal();"}
            $cpp+='        public int '+$method.Name+'('+($params -join ', ')+') { '+$body+' }'
            if($signal -ne 'Ignore'){
                $did=$method.GetCustomAttributes([Runtime.InteropServices.DispIdAttribute],$false)[0].Value
                $manifest += [PSCustomObject]@{interface_name=$name;guid=$type.GUID.ToString();member=$method.Name;disp_id=$did;signal=$signal}
            }
        }
        $cpp+='    }'
    }
    $cpp+='}'
    foreach($name in $map.Keys) {
        $count=@($manifest | Where-Object {$_.interface_name -eq $name}).Count
        if (($name -eq 'DSldWorksEvents' -and $count -ne 2) -or
            ($name -ne 'DSldWorksEvents' -and $count -ne 6)) {
            throw "Missing required callbacks for $name"
        }
    }
    [IO.File]::WriteAllLines("$dest\Sinks.g.cs",[string[]]$cpp,[Text.UTF8Encoding]::new($false))
    $manifest|ConvertTo-Json -Depth 4|Set-Content -Encoding ascii "$dest\events.json"

    $shared=@("$PSScriptRoot\CadContract.cs","$PSScriptRoot\RebindPolicy.cs","$PSScriptRoot\CopyChanges.cs","$PSScriptRoot\CopyEngine.cs",
              "$PSScriptRoot\CopyPlan.cs",$wire,"$PSScriptRoot\CadModel.cs","$PSScriptRoot\CadFaceKey.cs")
    $services=@($server,"$PSScriptRoot\WakeWindow.cs","$PSScriptRoot\BootLog.cs",
                "$PSScriptRoot\Events.cs","$dest\Sinks.g.cs")
    & $compiler @flags '/target:library' "/out:$dest\MechRunbook.Addin.dll" "$PSScriptRoot\Addin.cs" "$PSScriptRoot\DrainProbe.cs" "$PSScriptRoot\CadSession.cs" @services @shared
    if ($LASTEXITCODE -ne 0) {throw 'Add-in compilation failed'}

    # External STA sessions use no document events. The ordinary controller
    # and isolated desktop controller never load each other.
    $adapter="$PSScriptRoot\external\CadSession.cs"
    & $compiler @flags '/target:exe' "/out:$dest\MechLiveExternal.exe" "$PSScriptRoot\External.cs" $adapter @shared
    if ($LASTEXITCODE -ne 0) {throw 'Comparison controller compilation failed'}
    if ($LabExternal) {
        $lab=Join-Path $PSScriptRoot 'lab'
        $output=(New-Item -ItemType Directory -Path (Join-Path $dest 'lab')).FullName
        & $compiler @flags '/target:exe' "/out:$output\MechLiveExternal.exe" "$lab\External.cs" "$lab\PrivateDesktop.cs" "$lab\ExitWatch.cs" $adapter @shared
        if ($LASTEXITCODE -ne 0) {throw 'Isolated desktop controller compilation failed'}
    }
}
