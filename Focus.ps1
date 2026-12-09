param([switch]$StartMinimized)

# Compatibility entry point for shortcuts installed by the PowerShell version.
$launcher = Join-Path $PSScriptRoot 'Start.cmd'
if ($StartMinimized) {
    & $launcher --minimized
} else {
    & $launcher
}
exit $LASTEXITCODE
