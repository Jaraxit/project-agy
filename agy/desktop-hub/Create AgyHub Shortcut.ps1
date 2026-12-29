param(
    [string]$ShortcutName = "AgyHub"
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($ShortcutName) -or $ShortcutName -match '[\\/]' -or $ShortcutName -match '\.\.') {
    throw "Invalid ShortcutName: path separators and '..' are not allowed."
}
$invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
foreach ($ch in $invalidChars) {
    if ($ShortcutName.Contains($ch)) {
        throw "Invalid ShortcutName: contains illegal filename character."
    }
}
$safeName = $ShortcutName.Trim().TrimEnd('.')
if ([string]::IsNullOrWhiteSpace($safeName)) {
    throw "Invalid ShortcutName."
}
$hubDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcher = Join-Path $hubDir "Launch AgyHub Desktop.bat"
$iconPath = Join-Path $hubDir "icon.ico"
$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop "$safeName.lnk"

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
