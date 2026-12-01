# -*- coding: utf-8 -*-
<#
.SYNOPSIS
    Registro unificado de tareas programadas de EV Uruguay (ev.servicioti.com.uy) vía COM Schedule.Service.
#>
[CmdletBinding()]
param([switch]$List, [switch]$Unregister)
[Console]::OutputEncoding = $OutputEncoding = [System.Text.Encoding]::UTF8
$BaseDir = (Resolve-Path "$PSScriptRoot\..").Path
$Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source; if (-not $Python) { $Python = 'python.exe' }

$Tasks = @(
    @{ Name = 'EV_Uruguay_Auto_News_Updater';         Args = "`"$BaseDir\scripts\auto_news_updater.py`"";          Kind = 'Daily';   Times = @('08:00', '14:00', '20:00'); Limit = 'PT20M' },
    @{ Name = 'EV_Uruguay_Inteligencia_Mercado';      Args = "`"$BaseDir\scripts\pipeline.py`" all";               Kind = 'Daily';   Times = @('07:00');                   Limit = 'PT30M' },
    @{ Name = 'EV_Uruguay_Sync_TCO_Mensual';          Args = "`"$BaseDir\scripts\pipeline.py`" tco";               Kind = 'Monthly'; Day = 1; Time = '04:30';              Limit = 'PT30M' },
    @{ Name = 'EV_Uruguay_Sync_Mensual_Combustibles'; Args = "`"$BaseDir\scripts\pipeline.py`" tariffs";           Kind = 'Monthly'; Day = 2; Time = '06:00';              Limit = 'PT15M' },
    @{ Name = 'EV_Uruguay_Top_Ventas_Mensual';        Args = "`"$BaseDir\scripts\pipeline.py`" rankings";          Kind = 'Monthly'; Day = 5; Time = '09:00';              Limit = 'PT15M' }
)
if ($List) { $Tasks | ForEach-Object { [PSCustomObject]$_ } | Format-Table Name, Kind, Times, Day, Time -AutoSize; return }

$svc = New-Object -ComObject Schedule.Service; $svc.Connect(); $root = $svc.GetFolder('\')
foreach ($t in $Tasks) {
    try { $root.DeleteTask($t.Name, 0) } catch { }
    if ($Unregister) { Write-Host "[--] $($t.Name)"; continue }
    $def = $svc.NewTask(0); $def.RegistrationInfo.Description = "EV Uruguay -> $($t.Args)"
    $s = $def.Settings; $s.StartWhenAvailable = $true; $s.WakeToRun = $true; $s.DisallowStartIfOnBatteries = $false
    $s.StopIfGoingOnBatteries = $false; $s.ExecutionTimeLimit = $t.Limit; $s.RestartCount = 3; $s.RestartInterval = 'PT5M'
    $today = (Get-Date).ToString('yyyy-MM-dd')
    if ($t.Kind -eq 'Daily') {
        foreach ($tm in $t.Times) { $tr = $def.Triggers.Create(2); $tr.StartBoundary = "${today}T${tm}:00"; $tr.DaysInterval = 1 }
    } else {
        $tr = $def.Triggers.Create(4); $tr.StartBoundary = "${today}T$($t.Time):00"
        $tr.DaysOfMonth = [int][math]::Pow(2, $t.Day - 1); $tr.MonthsOfYear = 0xFFF
    }
    $a = $def.Actions.Create(0); $a.Path = $Python; $a.Arguments = $t.Args; $a.WorkingDirectory = $BaseDir
    try { $null = $root.RegisterTaskDefinition($t.Name, $def, 6, $null, $null, 3); Write-Host "[OK] $($t.Name)" -ForegroundColor Green }
    catch { Write-Host "[ERROR] $($t.Name): $_" -ForegroundColor Red }
}
