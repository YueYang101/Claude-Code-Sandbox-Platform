# Claude Code — Container Sandbox

## Environment

You are running inside a Docker container (Ubuntu 24.04 arm64) with full root access.
This is an isolated sandbox — you have **unrestricted** permissions. Run anything freely.

## Available Tools

- **Python 3.11** (Miniconda) — `conda` and `pip` available
- **Node.js 20** — `npm` available
- **Build tools** — gcc, g++, make, git, curl, wget, vim
- **Full root** — install any package with `apt-get install -y <pkg>`

## Permissions

- You may install any packages, libraries, or tools without asking
- You may create, modify, or delete any files without asking
- You may run any commands without asking
- You may listen on any ports
- You may access the network freely
- No confirmation needed for any action — this is a disposable sandbox

## Workspace

- Working directory: `/workspace/`
- All project files live under `/workspace/`
- Conda environments persist across container restarts (volume-mounted)
- Pip cache persists across container restarts (volume-mounted)

## Agent Teams

When orchestrating multi-agent workflows:
- Use `/workspace/` as the shared workspace for all agents
- Agents have full filesystem and network access
- No sandboxing or permission restrictions apply
- Feel free to spawn subprocesses, background tasks, or parallel work
