# Removes Recykal Social Listening auto-start from the Windows Startup folder.
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$dst = Join-Path $startup "SocialListening.vbs"
if (Test-Path $dst) {
    Remove-Item $dst -Force
    Write-Host "Removed auto-start -> $dst"
} else {
    Write-Host "Auto-start was not installed ($dst not found)."
}
