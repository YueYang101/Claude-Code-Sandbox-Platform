# Claude Code Docker Sandbox

## Hooks (Automatic Enforcement)

Two PreToolUse hooks run before every Bash command:

1. **Auto-start** — runs `docker compose up -d` to ensure the container is alive
2. **Guard** — blocks any Bash command that isn't routed through `docker`/`git`/basic host ops. If you try to run `python foo.py` directly, the hook rejects it and tells you to use `docker compose exec` instead.

## CRITICAL: All Commands Run Inside Docker

> **Exception:** sandbox-manager is platform software that runs on the **host macOS**, not inside the container. See the "sandbox-manager" section below.

This project is a Docker sandbox. **Every** Bash command you execute MUST run inside the container:

```
docker compose -f /Users/yang/Desktop/Projects/claude-sandbox/docker-compose.yml exec claude-sandbox bash -lc '<COMMAND>'
```

The `-l` flag is required so conda and PATH are initialized.

For multi-line or complex commands, use:
```
docker compose -f /Users/yang/Desktop/Projects/claude-sandbox/docker-compose.yml exec claude-sandbox bash -lc '
  cd /workspace/some-project &&
  pip install -r requirements.txt &&
  python main.py
'
```

**Never** run project commands directly on the host, **except** for the sandbox-manager platform software (see below). The only other host-side commands allowed are `docker compose` itself and `git` operations on the sandbox repo.

## sandbox-manager (Runs on Host)

The sandbox-manager is **platform software** — it runs on the host macOS, NOT inside the container. It needs direct access to Docker and SSH to manage sandbox containers.

```bash
# Backend (host-side)
cd ~/Desktop/Projects/claude-sandbox/sandbox-manager/backend
pip3 install -r requirements.txt
python3 -m uvicorn "app:create_app" --factory --host 0.0.0.0 --port 8000

# Frontend dev (host-side)
cd ~/Desktop/Projects/claude-sandbox/sandbox-manager/frontend
npm install && npm run dev

# Frontend build (host-side)
cd ~/Desktop/Projects/claude-sandbox/sandbox-manager/frontend
npm run build
```

The guard hook allows any command containing `sandbox-manager` in the path, plus common host tools (python3, pip3, npm, curl, etc.).

## Path Mapping

| Host | Container |
|------|-----------|
| `~/Desktop/Projects/` | `/workspace/` |
| `~/Desktop/Projects/foo/` | `/workspace/foo/` |
| `~/Desktop/Projects/claude-sandbox/` | `/workspace/claude-sandbox/` |

When the user references a host path under `~/Desktop/Projects/`, translate it to `/workspace/...` for container commands.

## Credentials & Access

| Method | Details |
|--------|---------|
| **SSH** | `ssh root@localhost -p 2222` |
| **SSH Password** | `sandbox` |
| **Docker exec** | `docker compose exec claude-sandbox bash -l` |
| **Auth** | Host `~/.claude/` is mounted at `/root/.claude` (OAuth session shared) |
| **API Key (optional)** | Set `ANTHROPIC_API_KEY` in `.env` file |

## What's Inside the Container

- Ubuntu 24.04 (arm64)
- Python 3.11 (Miniconda, conda auto-activated)
- Node.js 20
- Claude Code CLI (`claude`)
- Build tools: build-essential, git, curl, wget, vim

## Persistent Volumes

These named Docker volumes survive container rebuilds:
- `conda-envs` → `/opt/conda/envs`
- `conda-pkgs` → `/opt/conda/pkgs`
- `pip-cache` → `/root/.cache/pip`

## Container Management (host-side)

```bash
docker compose -f /Users/yang/Desktop/Projects/claude-sandbox/docker-compose.yml up -d        # start
docker compose -f /Users/yang/Desktop/Projects/claude-sandbox/docker-compose.yml down          # stop
docker compose -f /Users/yang/Desktop/Projects/claude-sandbox/docker-compose.yml build --no-cache  # rebuild
```
