# Daily Bedtime Story Image To WeChat

This repo runs a GitHub Actions workflow every day at 00:00 Asia/Shanghai
(16:00 UTC on the previous UTC day). It generates a gentle Chinese bedtime story, renders it as a PNG,
publishes the image through GitHub Pages, verifies the public image URL, then
sends the image to WeChat through PushPlus.

## Required Secrets

Set these in GitHub repository secrets:

- `OPENAI_API_KEY`
- `PUSHPLUS_TOKEN`
- `PUSHPLUS_SECRET_KEY`
- `PUSHPLUS_ENDPOINT`

Optional repository variables or secrets:

- `OPENAI_MODEL`, default `gpt-4.1-mini`
- `PUSHPLUS_CHANNEL`, default `wechat`
- `PUSHPLUS_TEMPLATE`, default `html`

Do not commit PushPlus or OpenAI credentials.

## GitHub Pages

In the GitHub repository settings, configure Pages to deploy from GitHub Actions.
The workflow deploys the generated `public/` directory, then sends the deployed
image URL to PushPlus. The image URL must be publicly reachable so WeChat can
load it.

## Manual Verification

Before trusting the daily schedule, run the workflow manually from the Actions
tab with `workflow_dispatch`. A valid run should show:

- The story image was generated.
- GitHub Pages deployed successfully.
- The image URL returned `HTTP 200` with an `image/*` content type.
- PushPlus returned code `200`.

## Optional GitHub Setup Script

After installing and logging in to GitHub CLI, the helper below can create the
private repo, push the current branch, and write GitHub Secrets without printing
secret values:

```powershell
$env:OPENAI_API_KEY = "<your OpenAI API key>"
.\scripts\Configure-GitHub.ps1
```

## Local Smoke Test

Use the bundled Python or any Python 3.12 environment with Pillow installed:

```powershell
python -m bedtime_story.automation sample --output outputs/sample-bedtime-story.png
python -m unittest discover -s tests
```
