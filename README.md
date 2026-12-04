# GitHub → Notion sync

[![CI and container publish](https://github.com/Skulldorom/github-notion-sync/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Skulldorom/github-notion-sync/actions/workflows/ci.yml)

Lightweight one-way issue synchronization. GitHub is read-only; Notion personal planning fields and manual board ordering are preserved. No ports, AI, database or subscription required. Run exactly one replica.

## Credentials

1. Create an internal Notion integration at https://www.notion.so/my-integrations with read, insert and update content. Connect it to the GitHub Issues database. Set NOTION_TOKEN.
2. Create fine-grained GitHub PATs at https://github.com/settings/personal-access-tokens for each resource owner. Select only intended repositories; Issues: Read-only and Metadata: Read-only. Organization approval may be required.
3. Copy settings from .env.example into your local .env or Portainer stack environment. Never commit secrets. Set NOTION_DATA_SOURCE_ID to your data source UUID (not the database page UUID), and GITHUB_REPOSITORIES to a comma-separated list of owner/repo names. Both are required.
4. For a single resource owner, set GITHUB_TOKEN. For multiple owners, set GITHUB_TOKENS_JSON to a JSON object mapping owner names to their own read-only tokens. Owner matching is case-insensitive. The single token is an optional fallback; omit it to require an explicit token per owner. In a .env file quote the JSON with single quotes; in Portainer's environment editor enter the JSON value directly.

## Notion database schema

Create a database with these exact property names and types:

| Property | Type | Options / purpose |
|---|---|---|
| Issue | Title | GitHub title |
| Repository | Text | owner/repo |
| Issue number | Number | GitHub issue number |
| GitHub link | URL | Unique issue URL |
| GitHub status | Select | Open, Closed |
| Labels | Multi-select (Text also supported) | GitHub labels |
| GitHub updated | Date | Last updated timestamp |
| Work next | Checkbox | Personal selection |
| Planning status | Select | Backlog, In progress, On hold |
| Personal priority | Select | High, Medium, Low |
| Personal notes | Text | Personal notes |

For an existing installation, upgrade the container before converting Labels from Text to Multi-select in Notion. Stop the old replica before changing the schema. The sync detects the property type each cycle and repopulates open issues from GitHub, including removed labels. Multi-select names escape `%` as `%25` and commas as `%2C` to avoid invalid Notion option names. Existing closed issues are not refreshed automatically. Test a dry run after conversion, then resume the single replica.

The last four properties are personal fields. Only new entries receive initial Work next and Planning status values. Existing personal fields are not modified. Use an unsorted Notion board filtered by Work next and grouped by Planning status to arrange your queue manually.

## Docker / Portainer

The CI workflow tests and smoke-builds on native AMD64 and ARM64 GitHub runners. On successful main-branch runs it publishes a multi-platform image to GitHub Container Registry. Use `latest` for routine updates or `sha-<full commit SHA>` to pin a build. The GHCR package owner may need to set its visibility to Public after the first publish to allow anonymous pulls.

Clone this repository or copy compose.yaml into Portainer as a new stack. Set the environment variables from .env.example in your stack (or a local .env with chmod 600). Do not commit actual values. No local Docker build is required.

For CLI testing with a local .env:

    docker compose pull
    docker compose run --rm github-notion-sync python /app/sync.py --dry-run
    docker compose run --rm github-notion-sync python /app/sync.py --once

Verify the Notion records and then start the single long-running replica with `docker compose up -d`, or deploy the stack in Portainer instead. Do not deploy both ways. Pull a new image and recreate the container to upgrade. The IMAGE_TAG variable optionally selects a specific SHA tag.

For local development only, build with `docker build -t github-notion-sync:local .`.

## Behavior and limitations

Every cycle fetches all open issues from the allowlist, excluding pull requests. Tracked open issues absent from a successful listing are checked individually; absence never implies closure. Closed issues that reopen are picked up by the open listing; edits to issues that remain closed are not refreshed. Historical closed issues are not imported. The service matches by issue URL and never deletes pages. Transferred/renamed issues may require manual reconciliation. Ambiguous creates are not retried until the next fresh Notion scan. Duplicate URLs fail closed. The sync patches only changed GitHub-owned metadata. Do not concurrently import or run multiple replicas. No descriptions or comments are copied; use the GitHub links.

Run python -m unittest -v for mocked unit tests. Live API and Docker deployment must be verified with your credentials. Monitor logs and API quotas. Polling interval is measured after a cycle finishes.
