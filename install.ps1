param(
    [ValidateSet("shared", "antigravity", "codex", "claude", "cursor", "all")]
    [string]$Target = "shared"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillSrc = Join-Path $RepoRoot "skills\human-voice"

if (-not (Test-Path $SkillSrc)) {
    throw "Skill source directory not found: $SkillSrc"
}

$TargetsMap = @{
    "shared"      = Join-Path $env:USERPROFILE ".agents\skills\human-voice"
    "antigravity" = Join-Path $env:USERPROFILE ".gemini\config\skills\human-voice"
    "codex"       = Join-Path $env:USERPROFILE ".codex\skills\human-voice"
    "claude"      = Join-Path $env:USERPROFILE ".claude\skills\human-voice"
    "cursor"      = Join-Path $env:USERPROFILE ".cursor\skills\human-voice"
}

$SelectedKeys = if ($Target -eq "all") { $TargetsMap.Keys } else { @($Target) }

foreach ($key in $SelectedKeys) {
    $dest = $TargetsMap[$key]
    $parent = Split-Path -Parent $dest
    if (-not (Test-Path $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    if (Test-Path $dest) {
        Remove-Item -Path $dest -Recurse -Force
    }
    Copy-Item -Path $SkillSrc -Destination $dest -Recurse -Force
    # Clean __pycache__ if copied
    Get-ChildItem -Path $dest -Filter "__pycache__" -Recurse -Directory -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    Write-Host "[OK] Installed human-voice skill ($key) -> $dest"
}
