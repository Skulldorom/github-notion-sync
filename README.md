# GitHub → Notion sync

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
| Labels | Text | GitHub labels |
| GitHub updated | Date | Last updated timestamp |
| Work next | Checkbox | Personal selection |
| Planning status | Select | Backlog, In progress, On hold |
| Personal priority | Select | High, Medium, Low |
| Personal notes | Text | Personal notes |

The last four properties are personal fields. Only new entries receive initial Work next and Planning status values. Existing personal fields are not modified. Use an unsorted Notion board filtered by Work next and grouped by Planning status to arrange your queue manually.

## Docker / Portainer

For initial testing on the Docker host, clone the repository (if private, use your own read-only repository credentials). Set environment variables in .env (chmod 600).

    docker compose build
    docker compose run --rm github-notion-sync python /app/sync.py --dry-run
    docker compose run --rm github-notion-sync python /app/sync.py --once

Verify Notion after the one-shot sync. In Portainer, go to Stacks > Add stack > Git repository, enable authentication only if the repository is private, use the HTTPS repository URL, reference refs/heads/main and compose.yaml. Enter stack environment variables from .env.example with actual secrets. Deploy one replica only, and do not run another copy from the terminal concurrently. The private Git repository credential needs Contents read access, distinct from the issue-reading credentials.

Alternatively use docker compose up -d on the host. Do not deploy both ways.

## Behavior and limitations

Every cycle fetches all open issues from the allowlist, excluding pull requests. Tracked open issues absent from a successful listing are checked individually; absence never implies closure. Closed issues that reopen are picked up by the open listing; edits to issues that remain closed are not refreshed. Historical closed issues are not imported. The service matches by issue URL and never deletes pages. Transferred/renamed issues may require manual reconciliation. Ambiguous creates are not retried until the next fresh Notion scan. Duplicate URLs fail closed. The sync patches only changed GitHub-owned metadata. Do not concurrently import or run multiple replicas. No descriptions or comments are copied; use the GitHub links.

Run python -m unittest -v for mocked unit tests. Live API and Docker deployment must be verified with your credentials. Monitor logs and API quotas. Polling interval is measured after a cycle finishes.
