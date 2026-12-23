param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Out){throw 'fresh directory required'}
$dest=(New-Item -ItemType Directory -Path $Out).FullName
# The simulated host and private audit directory are confined to this fresh output.
# Keep this path short enough for the same 180-character gate as the real recorder.
if ((Join-Path $dest ('strict_growth\Boot-'+('0'*32))).Length -gt 180) {throw 'Use a shorter output directory for the diagnostic tests'}
$d=Split-Path -Parent $PSScriptRoot
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /optimize+ /warnaserror /define:DRAIN_OFFLINE /r:System.Web.Extensions.dll /target:exe "/out:$dest\Offline.exe" "$PSScriptRoot\Offline.cs" "$d\BootLog.cs" "$d\LiveWire.cs" "$d\DrainProbe.cs"
if ($LASTEXITCODE -ne 0) {throw 'compile failed'}
foreach($case in 'ok','off','wrong','revoked','mta','acl','foreign','stale','dry','auto','abort','session','rejected','short','shutdown','timeout','append','partial','owner_growth','strict_growth','oversize','malformed'){
    $boot=(New-Item -ItemType Directory -Path "$dest\$case\Boot-$([Guid]::NewGuid().ToString('N'))" -Force).FullName
    if($case -ne 'acl'){
        $dir=Get-Item -LiteralPath $boot
        $user=[Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl=Get-Acl -LiteralPath $boot
        $acl.SetAccessRuleProtection($true,$false)
        $acl.SetOwner($user)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($user,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
        Set-Acl -LiteralPath $boot -AclObject $acl
    }
    & "$dest\Offline.exe" $boot $case | Tee-Object -FilePath "$dest\results.txt" -Append
    if ($LASTEXITCODE -ne 0) {throw "failure in $case"}
}
