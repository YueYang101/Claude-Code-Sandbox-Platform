# Claude Code Docker Sandbox

Isolated Ubuntu 24.04 container with Python, Conda, Node.js, and Claude Code pre-installed. Your entire `~/Desktop/Projects/` directory is mounted at `/workspace`.

## Quick Start

```bash
cd ~/Desktop/Projects/claude-sandbox
./start.sh          # Interactive menu
./start.sh claude   # Launch Claude Code directly
./start.sh bash     # Open a shell in the container
```

Or just start Claude Code in this directory — the container auto-starts via hook and all commands are routed through Docker automatically:

```bash
cd ~/Desktop/Projects/claude-sandbox
claude
```

## Credentials & Access

| Method | Details |
|--------|---------|
| **SSH** | `ssh root@localhost -p 2222` |
| **Password** | `sandbox` |
| **Docker exec** | `docker compose exec claude-sandbox bash -l` |

## Authentication

**OAuth (default):** The host's `~/.claude/` directory is mounted into the container at `/root/.claude`, so your existing login session is shared automatically — no re-login needed.

**API key (optional):** Create a `.env` file with `ANTHROPIC_API_KEY=sk-ant-...` if you prefer API key auth.

## What's Installed

- **Ubuntu 24.04** (arm64 / Apple Silicon)
- **Python 3.11** via Miniconda (conda auto-activated)
- **Node.js 20**
- **Claude Code** (`@anthropic-ai/claude-code`)
- **Build tools:** build-essential, git, curl, wget, vim

## Path Mapping

| Host | Container |
|------|-----------|
| `~/Desktop/Projects/` | `/workspace/` |
| `~/Desktop/Projects/foo/` | `/workspace/foo/` |

## Persistent Volumes

Conda environments, conda package cache, and pip cache are stored in named Docker volumes so they survive container rebuilds. To clear stale state after major image changes:

```bash
docker volume rm claude-sandbox_conda-envs claude-sandbox_conda-pkgs claude-sandbox_pip-cache
```

## Commands

| Command | Description |
|---------|-------------|
| `./start.sh claude` | Launch Claude Code with `--dangerously-skip-permissions` |
| `./start.sh bash` | Interactive bash shell (conda activated) |
| `./start.sh stop` | Stop the container |
| `./start.sh rebuild` | Rebuild image from scratch (no cache) |
| `./start.sh status` | Show container status |

## Rebuilding from Scratch

See `SETUP-PROMPT.md` for a pastable prompt that recreates this entire setup.
