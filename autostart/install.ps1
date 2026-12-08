# Installs Recykal Social Listening auto-start: copies SocialListening.vbs into the
# per-user Windows Startup folder (no admin rights needed). Runs at next sign-in.
$src = Join-Path $PSScriptRoot "SocialListening.vbs"
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$dst = Join-Path $startup "SocialListening.vbs"
Copy-Item $src $dst -Force
Write-Host "Installed auto-start -> $dst"
Write-Host "It will launch at the next Windows sign-in. To start it now, run the VBS directly."
