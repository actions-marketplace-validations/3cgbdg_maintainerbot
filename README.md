# MaintainerBot

MaintainerBot is a Docker-based GitHub Action that classifies newly opened issues with `gpt-4.1-mini`, applies labels automatically, and can optionally post a reply comment.

It is designed to be safe-by-default:
- labels only by default
- stricter confidence threshold for duplicate labels
- `needs-triage` fallback when confidence is low or APIs are temporarily unavailable

## Quick Start

Create `.github/workflows/maintainerbot.yml`:

```yaml
name: MaintainerBot

on:
  issues:
    types: [opened]

permissions:
  issues: write
  contents: read

jobs:
  triage:
    runs-on: ubuntu-latest
    steps:
      - uses: your-org/maintainerbot@v1
        with:
          openai_api_key: ${{ secrets.OPENAI_API_KEY }}
          github_token: ${{ github.token }}
          # auto_reply: true   # uncomment if you want short replies on bug/question/duplicate
```

### Test in this repository (before a release)

This repo includes [`.github/workflows/maintainerbot.yml`](.github/workflows/maintainerbot.yml), which runs the action from the same commit via `uses: ./` (after `actions/checkout`). That lets you verify labels, logs, and the step summary without publishing a version tag.

1. Push the repo to GitHub.
2. Add an Actions secret **`OPENAI_API_KEY`** (Settings → Secrets and variables → Actions).
3. Open a test issue and inspect the **MaintainerBot** workflow run.

Optional for a safer first run: set `dry_run: true` on the `uses: ./` step, confirm the summary and logs, then remove it.

### After you publish a version

Create a release tag (for example `v1.0.0`) and point consumers at `uses: your-org/maintainerbot@v1` (many projects also maintain a moving `v1` tag). Replace `your-org/maintainerbot` with your GitHub owner and repository name.

## Inputs

| Input | Required | Default | Description |
| --- | --- | --- | --- |
| `openai_api_key` | Yes | - | OpenAI API key used for classification |
| `github_token` | Yes | - | GitHub token with issue write permissions |
| `auto_reply` | No | `false` | Post reply comments when confidence is high enough (without this, you only get labels — `did_comment` stays `false`) |
| `dry_run` | No | `false` | Run classification but skip label/comment writes |
| `debug` | No | `false` | Enable verbose logs, including issue text |
| `confidence_threshold` | No | `0.7` | Minimum confidence for non-duplicate categories |
| `duplicate_threshold` | No | `0.9` | Minimum confidence for `duplicate` |
| `label_bug` | No | `bug` | Label name for bug category |
| `label_question` | No | `question` | Label name for question category |
| `label_duplicate` | No | `duplicate` | Label name for duplicate category |
| `label_spam` | No | `spam` | Label name for spam category |
| `label_needs_triage` | No | `needs-triage` | Label name for low-confidence or fallback cases |

## Outputs

| Output | Description |
| --- | --- |
| `category` | Final category (`bug`, `question`, `duplicate`, `spam`, or `needs-triage`) |
| `confidence` | Confidence score for final category |
| `label_applied` | Label name applied (or that would be applied in dry-run) |
| `duplicate_of` | Issue number for duplicates, otherwise empty |

In the job summary table, **`duplicate_of` shows `-`** when the issue is not classified as a duplicate (that is normal for `bug`, `question`, and `spam`).

## How It Works

1. Reads the issue payload from `GITHUB_EVENT_PATH`
2. Truncates body text (first 1500 + last 500 characters)
3. Fetches candidate similar issues from GitHub Search API
4. Calls `gpt-4.1-mini` with strict JSON output instructions
5. Validates output and applies confidence thresholds
6. Applies configured label (unless `dry_run=true`)
7. Optionally posts one idempotent comment with marker `<!-- maintainerbot -->`
8. Writes action outputs and a human-readable summary to `$GITHUB_STEP_SUMMARY`

## Safety and Reliability Notes

- Duplicate labels require higher confidence (`duplicate_threshold`)
- If duplicate reference does not match candidate issues, result becomes `needs-triage`
- Retries include exponential backoff, jitter, and `Retry-After` handling
- 403/429/5xx failures fall back safely to `needs-triage` behavior
- Logs are redacted by default (`debug=false`)

## Dry Run Behavior

`dry_run=true` still calls OpenAI for classification quality validation, but skips all GitHub writes (no labels, no comments).

## Privacy

Issue title and body are sent to the OpenAI API for classification. MaintainerBot does not persist issue content outside the current workflow run.

## Limitations

- Docker container actions require Linux runners (`runs-on: ubuntu-latest`)
- Auto-replies are English-only in v1
- Duplicate detection is best-effort and based on search candidates

## Local Development

Install dependencies and run tests:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
```
