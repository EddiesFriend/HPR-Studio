# Build the backend only. The host, web assets, maps and user data are separate.
[CmdletBinding()]
param(
    [string] $OutDir = (Join-Path $PSScriptRoot '..\tmp\engine_example'),
    [string] $Python = (Join-Path $PSScriptRoot '..\runtime-env\Scripts\python.exe'),
    [switch] $Replace
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Python = (Resolve-Path -LiteralPath $Python).Path
$OutDir = [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir))
$target = [IO.Path]::GetFullPath((Join-Path $OutDir 'engine'))
$buildRoot = Join-Path $root 'tmp\engine_package'
$job = Join-Path $buildRoot ('run-' + [Guid]::NewGuid().ToString('N').Substring(0,12))
$dist = Join-Path $job 'dist'
$staged = Join-Path $dist 'engine'
$cache = Join-Path $job 'cache'
$previous = Join-Path $job 'previous-engine'
$spec = Join-Path $PSScriptRoot 'HprEngine.spec'

function Assert-EnginePath([string] $Path) {
    $full = [IO.Path]::GetFullPath($Path)
    if (-not $full.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Engine build destination must be inside the project: $full"
    }
    $part = $full
    while ($part -and $part -ne $root) {
        if (Test-Path -LiteralPath $part) {
            $entry = Get-Item -LiteralPath $part -Force
            if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Do not build through a symbolic link or junction: $part"
            }
        }
        $part = [IO.Path]::GetDirectoryName($part)
    }
    foreach ($folder in @('backup','workspace','runtime-env')) {
        if ($full.StartsWith((Join-Path $root $folder) + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Invalid engine build destination: $full"
        }
    }
}

function Assert-EngineTarget {
    Assert-EnginePath $target
    if (Test-Path -LiteralPath $target) {
        if (-not $Replace) { throw "Already exists: $target. Use -Replace to archive and replace a previous build." }
        if (-not (Test-Path -LiteralPath (Join-Path $target 'HprEngine.exe') -PathType Leaf) -or
            -not (Test-Path -LiteralPath (Join-Path $target '_internal\python312.dll') -PathType Leaf)) {
            throw "Existing directory is not an HPR engine build: $target"
        }
        $unexpected = Get-ChildItem -LiteralPath $target -Force | Where-Object { $_.Name -notin @('HprEngine.exe','_internal') }
        if ($unexpected) { throw "Engine folder has unrelated files. Select a new output parent: $target" }
    }
}

Assert-EngineTarget
Assert-EnginePath $job
if (Test-Path -LiteralPath $job) { throw 'Build directory already exists' }
[void][IO.Directory]::CreateDirectory($cache)

# All build caches and temporary self-test data stay inside this unique job.
# Save and restore process variables so calling this from another script is safe.
$vars = @{
    'TEMP'=$cache; 'TMP'=$cache; 'TMPDIR'=$cache; 'HOME'=$cache
    'PYINSTALLER_CONFIG_DIR'=$cache; 'PIP_NO_CACHE_DIR'='1'; 'PIP_DISABLE_PIP_VERSION_CHECK'='1'
    'PYTHONNOUSERSITE'='1'; 'PYTHONDONTWRITEBYTECODE'='1'; 'PYTHONIOENCODING'='utf-8'
    'PYTHONPATH'=$null; 'PYTHONHOME'=$null
    'PATH'="$env:SystemRoot\System32;$env:SystemRoot"
}
$saved = @{}
Push-Location -LiteralPath $job
try {
    foreach ($key in $vars.Keys) {
        $saved[$key] = [Environment]::GetEnvironmentVariable($key,'Process')
        [Environment]::SetEnvironmentVariable($key,$vars[$key],'Process')
    }
    & $Python -I -B -m PyInstaller --distpath $dist --workpath (Join-Path $job 'build') --log-level WARN $spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed. Build folder retained at $job" }

    $exe = Join-Path $staged 'HprEngine.exe'
    $internal = Join-Path $staged '_internal'
    $media = Get-Content -Raw -LiteralPath (Join-Path $root 'tools\media-runtime\source\runtime-audit.json') -Encoding UTF8 |
        ConvertFrom-Json
    foreach ($file in $media.files.PSObject.Properties) {
        $item = Join-Path $internal $file.Name
        if ((Get-FileHash -LiteralPath $item -Algorithm SHA256).Hash -ne $file.Value.sha256) {
            throw "Media runtime did not retain the verified file: $($file.Name)"
        }
    }
    $report = & $exe --self-test
    if ($LASTEXITCODE -ne 0) { throw "Frozen self-test failed. Build folder retained at $job" }
    $result = $report | ConvertFrom-Json
    if (-not $result.ok -or $result.previewFrames -ne 30 -or -not $result.alpha16) {
        throw "Invalid self-test response. Build folder retained at $job"
    }
    [IO.File]::WriteAllText((Join-Path $job 'self-test.json'), [string]$report, (New-Object Text.UTF8Encoding($false)))

    $rows = foreach ($file in Get-ChildItem -LiteralPath $staged -Recurse -Force -File | Sort-Object FullName) {
        $name = $file.FullName.Substring($staged.Length+1).Replace('\','/')
        if ($name -match '(^|/)(av\.libs|numpy\.libs|workspace|backup|resource_map|node_modules|tools|web|tests?)/' -or
            $name -match '\.(bin|bndl|bik|bk2|sqlite3?|db|sps|pyc)$' -or
            $name -match '(^|/)((lib)?(x264|x265|openh264)|radvideo|ffmpeg|ffprobe|bink|ucrtbase|api-ms-|vcruntime|msvcp140|libscipy_openblas)') {
            throw "Unexpected payload in engine: $name"
        }
        [pscustomobject]@{path=$name; bytes=$file.Length; sha256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}
    }
    $manifest = $rows | ConvertTo-Json -Depth 3
    [IO.File]::WriteAllText((Join-Path $job 'payload.json'), $manifest, (New-Object Text.UTF8Encoding($false)))
    Assert-EnginePath $staged
    Assert-EnginePath $previous
    Assert-EngineTarget
    [void][IO.Directory]::CreateDirectory($OutDir)
    if (Test-Path -LiteralPath $target) {
        [IO.Directory]::Move($target,$previous)
        Write-Host "Previous engine preserved at $previous"
    }
    try {
        [IO.Directory]::Move($staged,$target)
    }
    catch {
        if ((Test-Path -LiteralPath $previous) -and -not (Test-Path -LiteralPath $target)) {
            [IO.Directory]::Move($previous,$target)
        }
        throw
    }
    [pscustomobject]@{
        Engine=(Join-Path $target 'HprEngine.exe')
        Files=$rows.Count
        Bytes=($rows | Measure-Object -Property bytes -Sum).Sum
        Report=$job
    }
}
finally {
    foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key,$saved[$key],'Process') }
    Pop-Location
}
