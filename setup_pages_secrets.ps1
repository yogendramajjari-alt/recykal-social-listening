# Loads the API keys from your local config.json straight into the GitHub repo's
# Secrets. The values are piped directly to `gh` and are NEVER printed anywhere.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File .\setup_pages_secrets.ps1
#
# Requires the GitHub CLI (gh). If you don't have it:
#   - Download the Windows zip from https://cli.github.com/  (portable, no admin needed)
#   - Unzip, then run  gh auth login  once (choose GitHub.com -> HTTPS -> browser)

param([string]$Repo = "yogendramajjari-alt/recykal-social-listening")

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
  Write-Host "gh CLI not found. Install it from https://cli.github.com/ (portable zip works without admin), run 'gh auth login', then re-run this script." -ForegroundColor Yellow
  Write-Host "No gh? Add the same secrets by hand in the GitHub UI (Settings > Secrets and variables > Actions)."
  exit 1
}

$cfg = Get-Content config.json -Raw | ConvertFrom-Json

# secret name  ->  value from config.json (paths match common.py _ENV_SECRETS)
$map = [ordered]@{
  "YOUTUBE_API_KEY"       = $cfg.youtube.api_key
  "IG_ACCESS_TOKEN"       = $cfg.instagram.access_token
  "FB_PAGE_TOKEN"         = $cfg.facebook.page_access_token
  "GEMINI_API_KEY"        = $cfg.ai.gemini_api_key
  "LINKEDIN_ACCESS_TOKEN" = $cfg.linkedin.access_token
}

foreach ($name in $map.Keys) {
  $val = $map[$name]
  if ([string]::IsNullOrWhiteSpace($val)) { Write-Host "skip  $name (empty in config.json)"; continue }
  $val | gh secret set $name --repo $Repo --body -   # value via stdin; not shown
  if ($?) { Write-Host "set   $name" -ForegroundColor Green } else { Write-Host "FAIL  $name" -ForegroundColor Red }
}
Write-Host "`nDone. Now: repo Settings > Pages > Source = GitHub Actions, then Actions tab > Run workflow."
