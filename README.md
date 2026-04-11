# MaintainerBot

MaintainerBot is a Docker-based GitHub Action that classifies newly opened issues with `gpt-4.1-mini`, applies labels automatically, and can optionally post a reply comment.

**Replace `YOUR_ORG/maintainerbot`** in the examples below with your GitHub user or organization and repository name.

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
      - uses: YOUR_ORG/maintainerbot@v1
        with:
          openai_api_key: ${{ secrets.OPENAI_API_KEY }}
          github_token: ${{ github.token }}
          # auto_reply: true   # uncomment if you want short replies on bug/question/duplicate
```

Pin to an exact release when you need reproducibility: `uses: YOUR_ORG/maintainerbot@v1.0.0`.

### Test in this repository (before a release)

This repo includes [`.github/workflows/maintainerbot.yml`](.github/workflows/maintainerbot.yml), which runs the action from the same commit via `uses: ./` (after `actions/checkout`). That lets you verify labels, logs, and the step summary without publishing a version tag.

1. Push the repo to GitHub.
2. Add an Actions secret **`OPENAI_API_KEY`** (Settings → Secrets and variables → Actions).
3. Open a test issue and inspect the **MaintainerBot** workflow run.

Optional for a safer first run: set `dry_run: true` on the `uses: ./` step, confirm the summary and logs, then remove it.

## Publishing a version (so others can `uses:` it)

Do this **after** the action works on GitHub (dogfood workflow + secret). Order:

1. **Commit and push** your default branch with everything you want in the release.
2. **Tag the release** (immutable version):

   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```

3. On GitHub: **Releases → Create a new release** → choose tag `v1.0.0`, add release notes, publish.
4. **Optional but common:** a **moving major tag** `v1` so workflows can stay on `uses: ...@v1` while you ship `v1.0.1`, `v1.1.0`, etc.:

   ```bash
   git tag -f v1 v1.0.0
   git push origin v1 -f
   ```

   `-f` **moves** the `v1` tag to point at the same commit as `v1.0.0` (or a newer v1-line release). Do **not** reuse or force-move **`v1.0.0`** — that name should stay on one commit.

5. **Tell users** to add the workflow snippet with `YOUR_ORG/maintainerbot@v1` (or `@v1.0.0`) and repository secret **`OPENAI_API_KEY`**.

The repository must be **public** if you want the GitHub Marketplace and frictionless discovery.

## GitHub Marketplace

Listing the action on the [GitHub Marketplace](https://github.com/marketplace?type=actions) makes it searchable and gives a standard install flow.

**Typical checklist:**

- Repo is **public**.
- [`action.yml`](action.yml) is valid and at the **root** of the ref users will pin (for example tag `v1.0.0`).
- **README** explains what it does, required secrets, and permissions (this file).
- **License** present (for example [`LICENSE`](LICENSE)).
- **Release** published from a tag (Marketplace versions are tied to releases).
- In the release UI, enable **Publish this Action to the GitHub Marketplace** if GitHub offers it. If anything is missing, GitHub will list what to fix.

Official guide: [Publishing actions in GitHub Marketplace](https://docs.github.com/en/actions/creating-actions/publishing-actions-in-github-marketplace).

## Helping people find it (beyond Marketplace)

| Step | What to do |
| --- | --- |
| **Repository About** | Short description + optional website or docs link. |
| **Topics** | Add tags such as `github-actions`, `actions`, `issues`, `triage`, `openai`, `maintainer-tools`, `automation`. |
| **Release notes** | Clear “what it does” and breaking changes for each version. |
| **Demo** | Optional: a tiny public repo that only runs MaintainerBot so people can copy the workflow. |
| **Community** | Post where maintainers hang out with the repo link and one YAML snippet. |
| **Curated lists** | Some “awesome GitHub Actions” lists accept PRs; follow each list’s contribution rules. |

Marketplace helps **discovery inside GitHub**; topics and posts help **discovery everywhere else**.

## Cost (rough)

Costs depend on issue length and OpenAI pricing. For typical issues, **`gpt-4.1-mini` is usually a small fraction of a cent per issue**. You pay OpenAI directly via your API key.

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

## License

See [LICENSE](LICENSE).
