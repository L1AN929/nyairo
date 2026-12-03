<#
.SYNOPSIS
    Prepare the native Windows backend (vendored Hermes venv + a neutral personal profile).

.DESCRIPTION
    Runs from the already-checked-out backend root. It reuses the same install mechanism as
    the Linux installer: `uv sync --frozen` against vendor/hermes (messaging + web extras),
    then scripts/setup_profile.py, then the same api_server binding + API_SERVER_KEY the
    desktop bootstrapper writes. It never calls WSL and never installs anything system-wide.

    Output is one JSON object per line: {"step","status","detail"}. Exit code is 0 on success.

.PARAMETER Profile
    Absolute personal data directory (outside the backend root), e.g. C:\Users\me\.nyairo

.PARAMETER Owner
    Local owner identifier. Default: local-owner

.PARAMETER Port
    api_server port written into the profile. Default: 8642

.PARAMETER SkipDeps
    Do not touch dependencies at all (no uv sync check). Takes precedence over -EnsureDeps.

.PARAMETER EnsureDeps
    Re-run the idempotent pinned sync (`uv sync --frozen`) even when the venv's
    python.exe already exists. Use this to finish a first-run dependency install
    that was interrupted: a runnable interpreter alone does not prove the pinned
    environment is complete. A `.nyairo-deps-complete` marker inside the venv
    records that the sync finished. Normal starts that already have the venv are
    unchanged and still emit "virtual environment already present".

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap_windows.ps1 -Profile C:\Users\me\.nyairo

.NOTES
    Then check and start it:
        python -X utf8 scripts\windows_runtime.py doctor  --profile C:\Users\me\.nyairo
        python -X utf8 scripts\windows_runtime.py gateway --profile C:\Users\me\.nyairo
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Profile,
    [string]$Owner = 'local-owner',
    [string]$BackendRoot = '',
    [int]$Port = 8642,
    [string]$SessionKey = 'agent:main:api_server:dm:local-owner',
    [switch]$SkipDeps,
    [switch]$EnsureDeps,
    [switch]$ForceBinding,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'

function Emit([string]$step, [string]$status, [string]$detail) {
    [pscustomobject]@{ step = $step; status = $status; detail = $detail } |
        ConvertTo-Json -Compress | Write-Output
}

function Fail([string]$step, [string]$detail) {
    Emit $step 'fail' $detail
    exit 1
}

if ($Help) {
    Write-Output 'bootstrap_windows.ps1 -Profile <absolute path> [-Owner local-owner] [-Port 8642]'
    Write-Output 'Prepares vendor/hermes/.venv (uv sync --frozen) and a neutral personal profile.'
    Write-Output 'Add -EnsureDeps to re-run the idempotent pinned sync (finish an interrupted first install).'
    Write-Output 'Then: python -X utf8 scripts\windows_runtime.py doctor  --profile <path>'
    Write-Output '      python -X utf8 scripts\windows_runtime.py gateway --profile <path>'
    exit 0
}

if (-not $BackendRoot) {
    $BackendRoot = Split-Path -Parent $PSScriptRoot
}
$root = (Resolve-Path -LiteralPath $BackendRoot).Path

# Profile must be an absolute path that does not overlap the program tree.
if (-not [System.IO.Path]::IsPathRooted($Profile)) {
    Fail 'args' "Profile must be an absolute path: $Profile"
}
$profilePath = [System.IO.Path]::GetFullPath($Profile).TrimEnd('\', '/')
$rootFull = [System.IO.Path]::GetFullPath($root).TrimEnd('\', '/')
if ($profilePath -eq $rootFull -or $profilePath.StartsWith($rootFull + [System.IO.Path]::DirectorySeparatorChar)) {
    Fail 'args' "Profile must live outside the backend root: $profilePath"
}
if ($profilePath -eq [System.IO.Path]::GetPathRoot($profilePath)) {
    Fail 'args' 'Profile must not be a drive root'
}

$venvDir = Join-Path $root 'vendor\hermes\.venv'
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
$depsMarker = Join-Path $venvDir '.nyairo-deps-complete'
$hermesDir = Join-Path $root 'vendor\hermes'

function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        (Join-Path $env:USERPROFILE '.local\bin\uv.exe'),
        (Join-Path $env:LOCALAPPDATA 'uv\uv.exe'),
        (Join-Path $env:USERPROFILE '.cargo\bin\uv.exe')
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    return $null
}

function Find-Python313 {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        try {
            $exe = & py -3.13 -c "import sys;print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
        } catch { }
    }
    return $null
}

# ── 1. dependencies (skip when the venv already exists) ───────────────────────
# A runnable python.exe does not prove the pinned environment is complete: a first
# sync that was interrupted leaves the interpreter with missing packages. -EnsureDeps
# re-runs the idempotent `uv sync --frozen`; the .nyairo-deps-complete marker records
# that the pinned sync finished so a normal later start can skip it again.
if ($SkipDeps) {
    Emit 'deps' 'ok' 'skipped'
}
elseif ((Test-Path -LiteralPath $venvPy) -and -not $EnsureDeps) {
    Emit 'deps' 'ok' 'virtual environment already present'
}
else {
    $uv = Find-Uv
    if (-not $uv) {
        Fail 'deps' ("uv not found. Install it under your user dir (e.g. %USERPROFILE%\.local\bin\uv.exe) " +
            'from https://docs.astral.sh/uv/ and rerun. Pins are unchanged.')
    }
    Emit 'deps' 'running' "uv sync --frozen ($uv)"
    $py313 = Find-Python313
    if (-not $py313) {
        try {
            & $uv python install 3.13 | Out-Null
            $py313 = (& $uv python find 3.13 2>$null)
        } catch { }
    }
    $log = Join-Path $env:TEMP 'nyairo-native-deps.log'
    $syncArgs = @('sync', '--project', $hermesDir, '--frozen', '--extra', 'messaging', '--extra', 'web')
    if ($py313) { $syncArgs += @('--python', $py313.Trim()) }
    $env:UV_PYTHON = '3.13'
    & $uv @syncArgs *> $log
    if ($LASTEXITCODE -ne 0) {
        Fail 'deps' ("dependency install failed (pins unchanged). Log: $log . Recovery: ensure network/proxy access " +
            'to the configured package index, then rerun this script.')
    }
    if (-not (Test-Path -LiteralPath $venvPy)) {
        Fail 'deps' "uv sync completed but the venv is missing: $venvPy"
    }
    try { Set-Content -LiteralPath $depsMarker -Value (Get-Date -Format o) -Encoding ASCII } catch { }
    Emit 'deps' 'ok' (& $venvPy --version 2>&1 | Out-String).Trim()
}

# ── 2. neutral personal profile (never overwrite an existing one) ─────────────
$profileConfig = Join-Path $profilePath 'chiyo\config.json'
if (Test-Path -LiteralPath $profileConfig) {
    Emit 'profile' 'ok' 'existing profile preserved'
}
else {
    if ((Test-Path -LiteralPath (Join-Path $profilePath 'plugins\chiyo'))) {
        Fail 'profile' "profile has a plugin but no chiyo/config.json; review it instead of overwriting: $profilePath"
    }
    Emit 'profile' 'running' "creating neutral profile at $profilePath"
    & $venvPy -B (Join-Path $root 'scripts\setup_profile.py') --home $profilePath --owner $Owner --memory --life --allow-local-owner *> (Join-Path $env:TEMP 'nyairo-native-profile.log')
    if ($LASTEXITCODE -ne 0) {
        Fail 'profile' ("setup_profile.py failed. Log: " + (Join-Path $env:TEMP 'nyairo-native-profile.log'))
    }
    Emit 'profile' 'ok' $profilePath
}

# ── 3. api_server binding + key (same shape the desktop bootstrapper writes) ──
$envFile = Join-Path $profilePath '.env'
$bindingReady = $false
if (-not $ForceBinding) {
    $cfgText = ''
    if (Test-Path -LiteralPath (Join-Path $profilePath 'config.yaml')) {
        $cfgText = Get-Content -LiteralPath (Join-Path $profilePath 'config.yaml') -Raw
    }
    $envText = ''
    if (Test-Path -LiteralPath $envFile) {
        $envText = Get-Content -LiteralPath $envFile -Raw
    }
    if ($cfgText -match '(?ms)^gateway:.*?api_server:.*?enabled:\s*true' -and $envText -match '(?m)^API_SERVER_KEY=\S{16,}') {
        $bindingReady = $true
    }
}
if ($bindingReady) {
    Emit 'binding' 'ok' 'api_server binding already configured'
}
else {
    Emit 'binding' 'running' "writing gateway.api_server and API_SERVER_KEY"
    $binder = Join-Path $env:TEMP 'nyairo-native-binding.py'
    @'
import json, os, secrets, sys
from pathlib import Path
import yaml

profile = Path(sys.argv[1]); port = int(sys.argv[2]); skey = sys.argv[3]

cfg_path = profile / "config.yaml"
cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
cfg.setdefault("context", {})["engine"] = "chiyo"
plugins = cfg.setdefault("plugins", {})
enabled = plugins.get("enabled") or []
plugins["enabled"] = list(dict.fromkeys([*enabled, "chiyo"]))
mem = cfg.setdefault("memory", {})
mem["memory_enabled"] = False
mem["user_profile_enabled"] = False
mem["provider"] = None
gw = cfg.setdefault("gateway", {})
api = gw.setdefault("api_server", {})
api["enabled"] = True
api["host"] = "127.0.0.1"
api["port"] = port
cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")

p = profile / "chiyo" / "config.json"
c = json.loads(p.read_text(encoding="utf-8"))
b = c.setdefault("gateway_bindings", {})
lst = b.setdefault("api_server", [])
if skey not in lst:
    lst.append(skey)
p.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")

envf = profile / ".env"
lines = envf.read_text(encoding="utf-8").splitlines() if envf.exists() else []
out, have = [], False
for line in lines:
    if line.startswith("API_SERVER_KEY="):
        value = line.split("=", 1)[1].strip()
        if len(value) >= 16:
            out.append(line); have = True
        continue
    out.append(line)
if not have:
    out.append("API_SERVER_KEY=" + secrets.token_urlsafe(24))
envf.write_text("\n".join(out) + "\n", encoding="utf-8")
try:
    os.chmod(envf, 0o600)
except OSError:
    pass
print("ok")
'@ | Set-Content -LiteralPath $binder -Encoding UTF8
    & $venvPy -B $binder $profilePath $Port $SessionKey *> (Join-Path $env:TEMP 'nyairo-native-binding.log')
    if ($LASTEXITCODE -ne 0) {
        Fail 'binding' ("binding failed. Log: " + (Join-Path $env:TEMP 'nyairo-native-binding.log'))
    }
    Emit 'binding' 'ok' 'api_server + session binding + key ready'
}

# ── 4. doctor: prove the material is complete before handing off to Go ───────
Emit 'doctor' 'running' 'checking native runtime material'
$doctorOut = & $venvPy -X utf8 (Join-Path $root 'scripts\windows_runtime.py') doctor --profile $profilePath 2>&1
$doctorCode = $LASTEXITCODE
$doctorJson = $null
try { $doctorJson = ($doctorOut | Out-String | ConvertFrom-Json) } catch { }
if ($doctorCode -ne 0 -or -not $doctorJson -or -not $doctorJson.ok) {
    Fail 'doctor' (($doctorOut | Out-String).Trim())
}
Emit 'doctor' 'ok' ("port=" + $doctorJson.gateway.port + " python=" + $doctorJson.python_version)

exit 0
