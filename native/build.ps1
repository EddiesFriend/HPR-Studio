[CmdletBinding()]
param(
    [string]$OutDir = (Join-Path $PSScriptRoot '..'),
    [string]$Icon,
    [switch]$Dev,
    [string]$Sdk = (Join-Path $PSScriptRoot '..\tools\wv2')
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$Sdk = (Resolve-Path -LiteralPath $Sdk).Path
$managed = Join-Path $Sdk 'lib\net462\Microsoft.Web.WebView2.Core.dll'
$loader = Join-Path $Sdk 'runtimes\win-x64\native\WebView2Loader.dll'
foreach ($item in @($compiler, $managed, $loader)) {
    if (-not (Test-Path -LiteralPath $item -PathType Leaf)) { throw "Missing dependency $item" }
}

$OutDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
[void][IO.Directory]::CreateDirectory($OutDir)
$name = if ($Dev) { 'HPR Studio Dev.exe' } else { 'HPR Studio.exe' }
$exe = Join-Path $OutDir $name
$sources = @('Program.cs','Language.cs','Engine.cs','Browser.cs','Dialogs.cs','ExportLocator.cs','StudioWindow.cs','Welcome.cs')
$flags = @('/nologo','/noconfig','/target:winexe','/platform:x64','/optimize+',
    '/debug-','/langversion:5','/codepage:65001','/utf8output','/warn:4','/warnaserror+',
    '/reference:System.dll','/reference:System.Core.dll','/reference:System.Drawing.dll',
    '/reference:System.Windows.Forms.dll','/reference:System.Web.Extensions.dll',
    "/reference:$managed","/out:$exe","/win32manifest:$PSScriptRoot\app.manifest")
if ($Dev) {
    $flags += '/define:AUDIT'
    $sources += @('Audit.cs','AuditPicker.cs')
}
if ($Icon) {
    $iconPath = (Resolve-Path -LiteralPath $Icon).Path
    $flags += '/win32icon:' + $iconPath
}
$flags += @($sources | ForEach-Object { Join-Path $PSScriptRoot $_ })
& $compiler @flags
if ($LASTEXITCODE -ne 0) { throw "C# compilation failed ($LASTEXITCODE)" }

function Copy-HostDependency([string]$Source, [string]$Destination) {
    $target = Join-Path $Destination ([IO.Path]::GetFileName($Source))
    if ((Test-Path -LiteralPath $target -PathType Leaf) -and
        ((Get-FileHash -LiteralPath $target).Hash -eq (Get-FileHash -LiteralPath $Source).Hash)) { return }
    Copy-Item -LiteralPath $Source -Destination $target -Force
}
Copy-HostDependency $managed $OutDir
Copy-HostDependency $loader $OutDir
$notices = Join-Path $OutDir 'licenses\WebView2'
[void][IO.Directory]::CreateDirectory($notices)
Copy-HostDependency (Join-Path $Sdk 'LICENSE.txt') $notices
Copy-HostDependency (Join-Path $Sdk 'NOTICE.txt') $notices
Write-Output $exe
