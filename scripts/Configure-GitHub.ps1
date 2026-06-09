param(
  [string]$RepoName = "bedtime-story-wechat",
  [string]$PushPlusConfigPath = "$env:USERPROFILE\.codex\pushplus-config.json",
  [string]$OpenAIModel = "gpt-4.1-mini"
)

$ErrorActionPreference = "Stop"

function Require-Command($Name) {
  if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
    throw "$Name is required. Install it and run 'gh auth login' before using this script."
  }
}

function Set-GitHubSecret($Name, $Value) {
  if (-not $Value) {
    throw "$Name is empty."
  }
  $Value | gh secret set $Name --body-file - | Out-Null
}

Require-Command "gh"
Require-Command "git"
gh auth status | Out-Null

if (-not (Test-Path -LiteralPath $PushPlusConfigPath)) {
  throw "PushPlus config not found: $PushPlusConfigPath"
}

$pushPlus = Get-Content -LiteralPath $PushPlusConfigPath -Raw | ConvertFrom-Json
if (-not $env:OPENAI_API_KEY) {
  throw "Set OPENAI_API_KEY in this shell before running this script."
}

$remote = git remote get-url origin 2>$null
if (-not $remote) {
  gh repo create $RepoName --private --source . --remote origin --push | Out-Null
} else {
  git push -u origin main
}

Set-GitHubSecret "OPENAI_API_KEY" $env:OPENAI_API_KEY
Set-GitHubSecret "PUSHPLUS_TOKEN" $pushPlus.token
Set-GitHubSecret "PUSHPLUS_SECRET_KEY" $pushPlus.secretKey
Set-GitHubSecret "PUSHPLUS_ENDPOINT" $pushPlus.endpoint

if ($pushPlus.channel) {
  gh variable set PUSHPLUS_CHANNEL --body $pushPlus.channel | Out-Null
}
if ($pushPlus.template) {
  gh variable set PUSHPLUS_TEMPLATE --body $pushPlus.template | Out-Null
}
if ($OpenAIModel) {
  gh variable set OPENAI_MODEL --body $OpenAIModel | Out-Null
}

Write-Output "GitHub repository and secrets configured. Enable Pages from GitHub Actions if the first workflow run asks for it."
