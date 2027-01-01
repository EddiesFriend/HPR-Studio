[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Plan,
    [string]$AppDir = (Join-Path $PSScriptRoot '..')
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$program = (Resolve-Path -LiteralPath (Join-Path $AppDir 'HPR Studio Dev.exe')).Path
$scriptFile = (Resolve-Path -LiteralPath $Plan).Path
if (-not (Test-Path -LiteralPath $scriptFile -PathType Leaf)) { throw 'Audit plan file required.' }
$arguments = '--audit "' + $scriptFile + '"'
$process = Start-Process -FilePath $program -WindowStyle Hidden -ArgumentList $arguments -Wait -PassThru
if ($process.ExitCode -eq 73) { throw 'HPR Studio is already running. The existing session was left untouched.' }
if ($process.ExitCode -ne 0) { throw "Desktop audit failed ($($process.ExitCode)). Check report.json and workspace/logs/native.log." }
Write-Output 'Desktop audit passed.'
