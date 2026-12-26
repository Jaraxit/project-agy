param(
    [string]$ShortcutName = "AgyHub"
)

$ErrorActionPreference = "Stop"
$hubDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcher = Join-Path $hubDir "Launch AgyHub Desktop.bat"
$iconPath = Join-Path $hubDir "icon.ico"
$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop "$ShortcutName.lnk"

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($lnkPath)
$sc.TargetPath = $launcher
$sc.WorkingDirectory = $hubDir
$sc.Description = "AgyHub — Project AGY Desktop Control Panel"
$sc.WindowStyle = 7
if (Test-Path $iconPath) {
    $sc.IconLocation = "$iconPath,0"
}
$sc.Save()

Write-Output "Created shortcut: $lnkPath"
