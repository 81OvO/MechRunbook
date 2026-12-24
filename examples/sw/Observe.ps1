# Read-only inspection of SolidWorks processes and Windows event channels.
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Since,
      [Parameter(Mandatory)][ValidateRange(1000,9999)][int]$ReleaseYear,
      [int]$OwnerPID=0)
$ErrorActionPreference='Stop'
$begin=[DateTimeOffset]::ParseExact($Since,'o',[Globalization.CultureInfo]::InvariantCulture)
$end=[DateTimeOffset]::Now
if ($end -le $begin -or ($end-$begin).TotalHours -gt 2) { throw 'Invalid observation interval' }
$rows=[ordered]@{}
$hits=@()
$pattern='(SLDWORKS|SwLab|ExampleLab|MateLab|swvbaserver|SwCefSubProc|cwanalysisproc|cwmeshproc|cwbcbfmesh|[dhn]?star)\.exe|SOLIDWORKS\s+' + $ReleaseYear + '(?![0-9])'
foreach($name in 'Application','System') {
    if(-not (Get-WinEvent -ListLog $name).IsEnabled) { throw "Disabled log $name" }
    $oldest=(Get-WinEvent -LogName $name -Oldest -MaxEvents 1).TimeCreated
    if ($oldest -gt $begin.LocalDateTime) { throw "Insufficient log retention $name" }
    $ids=if($name -eq 'Application') {1000,1001,1002,1023,1026} else {26}
    $query=@{LogName=$name;Id=[int[]]@($ids);StartTime=$begin.LocalDateTime;EndTime=$end.LocalDateTime}
    try { $events=@(Get-WinEvent -FilterHashtable $query) }
    catch {if($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*'){throw};$events=@()}
    foreach($e in $events){
        if (($OwnerPID -gt 0 -and $e.ProcessId -eq $OwnerPID) -or
            $e.ToXml() -match $pattern) {
            $hits+=[ordered]@{channel=$name;id=$e.Id;record=$e.RecordId;when=$e.TimeCreated.ToString('o');provider=$e.ProviderName}
        }
    }
    $rows[$name]=[ordered]@{ids=@($ids);examined=$events.Count;oldest=$oldest.ToString('o')}
}
$processes=@(Get-Process -Name SLDWORKS,cwanalysisproc,cwmeshproc,cwbcbfmesh,star,dstar,hstar,nstar -ErrorAction SilentlyContinue | ForEach-Object {$_.Id})
[ordered]@{year=$ReleaseYear;from=$begin.ToString('o');through=$end.ToString('o');channels=$rows;hits=$hits;cad_pids=$processes} |
    ConvertTo-Json -Depth 8 -Compress
