param(
    [switch]$BuildRust,
    [switch]$SkipHook
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$SyncScript = Join-Path $Root "scripts\sync_plugin.ps1"

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js is required for Gemini Web Composer / Tailscale Bridge (winget install OpenJS.NodeJS.LTS)."
}

Write-Host "[Gemini Web] Syncing optional tailscale-bridge plugin to %USERPROFILE%\.gemini\config\plugins\tailscale-bridge..."
$syncArgs = @{ Direction = "ToLocal" }
if ($SkipHook) { $syncArgs["SkipHook"] = $true }
& $SyncScript @syncArgs

if ($BuildRust) {
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
        Write-Warning "Rust/Cargo not found — skipping agy-theme-daemon build. Install Rust from https://rustup.rs to enable the theme/composer CDP loader."
    } else {
        Write-Host "[Gemini Web] Building agy-theme-daemon (release)..."
        Push-Location $Root
        try {
            cargo build --release
            if ($LASTEXITCODE -ne 0) { throw "cargo build --release failed" }
        } finally {
            Pop-Location
        }
    }
}

Write-Host ""
Write-Host "[Gemini Web] Optional integration installed!"
Write-Host "  Credits (MIT): Asa (Vumb-VibeCoder), furinamikuvn (Nukumizu), giakiet22102006"
Write-Host "  Bridge port: 127.0.0.1:8788 (separate from AgyHub 8765 and AgyConsole 7799)"
Write-Host "  Next: run 'start-antigravity-mod.bat' (after -BuildRust) and sign in to https://gemini.google.com once inside the dedicated Chrome profile."
