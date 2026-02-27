# Claude Code Docker Sandbox — Reusable Setup Prompt

Copy everything below the line and paste it into a fresh Claude Code session to deploy a customized sandbox. Works on any **Ubuntu 24.04** target (local or remote).

---

## Fill In Your Values

Replace **every** occurrence of these placeholders in the instructions below before following them (or let Claude Code do the substitution when you paste this prompt):

| Placeholder | Example | Description |
|---|---|---|
| `__SANDBOX_NAME__` | `yang` | Short name for this sandbox (used in container name, directory) |
| `__HOST__` | `192.168.8.198` | Target machine IP or hostname |
| `__USER__` | `lc` | SSH username on the target machine |
| `__PASSWORD__` | `iop[]` | SSH password for the target (or use keys) |
| `__SSH_PORT__` | `2222` | Host port mapped to container SSH (use different ports for multiple users) |
| `__PROJECTS_DIR__` | `/home/lc/Desktop/Projects` | Absolute path to the projects directory on the target |

**Multi-user example:** Deploy two sandboxes on the same host with different names and ports:
- User yang: `__SANDBOX_NAME__=yang`, `__SSH_PORT__=2222`
- User alice: `__SANDBOX_NAME__=alice`, `__SSH_PORT__=2223`

> **Important:** Replace placeholders in ALL files and commands. Do not leave any `__PLACEHOLDER__` literals in the written files.

---

## Task

SSH to `__USER__@__HOST__` (password: `__PASSWORD__`) and create a Docker-based Claude Code sandbox at `__PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/`. The container name will be `__SANDBOX_NAME__-sandbox`. Install Docker if not present, create all files, build the image, start the container, and verify.

## Step 1: Test SSH Connectivity

```bash
sshpass -p'__PASSWORD__' ssh -o StrictHostKeyChecking=no __USER__@__HOST__ "echo OK"
```

If `sshpass` is not available, use plain `ssh __USER__@__HOST__` and enter the password when prompted.

## Step 2: Install Docker (if not present)

SSH to the target and check:

```bash
ssh __USER__@__HOST__ "docker --version"
```

If Docker is not installed, run:

```bash
ssh __USER__@__HOST__ 'bash -s' << 'INSTALL_EOF'
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker $USER
sudo systemctl enable docker
sudo systemctl start docker
INSTALL_EOF
```

## Step 3: Create Directory Structure

```bash
ssh __USER__@__HOST__ "mkdir -p __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/.claude/hooks"
```

## Step 4: Write All Files

Write each file to the remote host via SSH. The sandbox directory is `__PROJECTS_DIR__/__SANDBOX_NAME__-sandbox`.

### File 1: Dockerfile

```dockerfile
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

# Layer 1: System packages
RUN apt-get update && apt-get install -y \
    build-essential \
    git \
    curl \
    wget \
    openssh-server \
    vim \
    sudo \
    ca-certificates \
    gnupg \
    && rm -rf /var/lib/apt/lists/*

# Layer 2: Miniconda (auto-detect architecture)
RUN wget -q https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-$(uname -m).sh -O /tmp/miniconda.sh \
    && bash /tmp/miniconda.sh -b -p /opt/conda \
    && rm /tmp/miniconda.sh \
    && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main \
    && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r \
    && /opt/conda/bin/conda install -y python=3.11 \
    && /opt/conda/bin/conda clean -afy

ENV PATH="/opt/conda/bin:$PATH"

# Layer 3: Node.js 20 via NodeSource
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# Layer 4: SSH config
RUN mkdir -p /var/run/sshd \
    && echo 'root:sandbox' | chpasswd \
    && sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin yes/' /etc/ssh/sshd_config \
    && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication yes/' /etc/ssh/sshd_config

# Layer 5: Claude Code
RUN npm install -g @anthropic-ai/claude-code

# Layer 6: Shell profile — conda init + auto-activate base
RUN /opt/conda/bin/conda init bash \
    && echo 'conda activate base' >> /root/.bashrc

WORKDIR /workspace
EXPOSE 22
CMD ["/usr/sbin/sshd", "-D"]
```

### File 2: docker-compose.yml

```yaml
services:
  __SANDBOX_NAME__-sandbox:
    build: .
    container_name: __SANDBOX_NAME__-sandbox
    restart: unless-stopped
    ports:
      - "__SSH_PORT__:22"
    volumes:
      - __PROJECTS_DIR__:/workspace
      - ~/.claude:/root/.claude
      - conda-envs:/opt/conda/envs
      - conda-pkgs:/opt/conda/pkgs
      - pip-cache:/root/.cache/pip
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}
    stdin_open: true
    tty: true

volumes:
  conda-envs:
  conda-pkgs:
  pip-cache:
```

**Volume notes:**
- `__PROJECTS_DIR__:/workspace` — all projects accessible inside container
- `~/.claude:/root/.claude` — shares host OAuth session (no re-login needed)
- Three named volumes persist conda envs, conda package cache, and pip cache across rebuilds

### File 3: start.sh (chmod +x)

```bash
#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

COMPOSE="docker compose"
SERVICE="__SANDBOX_NAME__-sandbox"

# Ensure image is built and container is running
ensure_running() {
    if ! $COMPOSE ps --status running | grep -q "$SERVICE"; then
        echo "Starting sandbox container..."
        $COMPOSE up -d --build
        sleep 2
    fi
}

cmd_claude() {
    ensure_running
    $COMPOSE exec $SERVICE bash -lc "claude --dangerously-skip-permissions"
}

cmd_bash() {
    ensure_running
    $COMPOSE exec $SERVICE bash -l
}

cmd_stop() {
    echo "Stopping sandbox..."
    $COMPOSE down
    echo "Sandbox stopped."
}

cmd_rebuild() {
    echo "Rebuilding sandbox image..."
    $COMPOSE down
    $COMPOSE build --no-cache
    $COMPOSE up -d
    echo "Sandbox rebuilt and running."
}

cmd_status() {
    $COMPOSE ps
}

show_menu() {
    echo ""
    echo "Claude Code Docker Sandbox (__SANDBOX_NAME__)"
    echo "==========================================="
    echo ""
    echo "  1) claude  — Launch Claude Code (--dangerously-skip-permissions)"
    echo "  2) bash    — Open a bash shell in the container"
    echo "  3) stop    — Stop the sandbox container"
    echo "  4) rebuild — Rebuild image from scratch (no cache)"
    echo "  5) status  — Show container status"
    echo "  6) exit    — Quit this menu"
    echo ""
    echo "  SSH access: ssh root@__HOST__ -p __SSH_PORT__  (password: sandbox)"
    echo ""
    read -rp "Choose [1-6]: " choice
    case "$choice" in
        1|claude)  cmd_claude ;;
        2|bash)    cmd_bash ;;
        3|stop)    cmd_stop ;;
        4|rebuild) cmd_rebuild ;;
        5|status)  cmd_status ;;
        6|exit)    echo "Bye." ; exit 0 ;;
        *)         echo "Invalid choice." ; show_menu ;;
    esac
}

# Direct CLI usage
if [[ $# -gt 0 ]]; then
    case "$1" in
        claude)  cmd_claude ;;
        bash)    cmd_bash ;;
        stop)    cmd_stop ;;
        rebuild) cmd_rebuild ;;
        status)  cmd_status ;;
        *)       echo "Usage: $0 {claude|bash|stop|rebuild|status}" ; exit 1 ;;
    esac
else
    show_menu
fi
```

### File 4: .claude/settings.json

```json
{
  "permissions": {
    "allow": [
      "Bash(docker *)",
      "Bash(git *)",
      "Bash(ls *)",
      "Bash(chmod *)",
      "Bash(mkdir *)",
      "Read",
      "Write",
      "Edit",
      "Glob",
      "Grep",
      "WebFetch",
      "WebSearch",
      "NotebookEdit",
      "Task"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "command": "cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox && docker compose up -d 2>/dev/null || true"
          },
          {
            "type": "command",
            "command": "__PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/.claude/hooks/guard.sh"
          }
        ]
      }
    ]
  }
}
```

**What this does:**

- **Permissions:** Auto-approve docker, git, and file operation tools — safe because the guard hook blocks anything dangerous
- **Auto-start hook:** Before every Bash call, ensures the container is alive (idempotent, ~0.5s if running)
- **Guard hook:** Blocks any Bash command not routed through `docker`/`git`/basic host ops

### File 5: .claude/hooks/guard.sh (chmod +x)

```bash
#!/usr/bin/env bash
# PreToolUse guard: ensures all Bash commands go through the Docker container.
# Exit 0 = allow, Exit 2 = block (stderr shown as reason)

# Parse the command from TOOL_INPUT (JSON)
CMD=$(echo "$TOOL_INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('command',''))" 2>/dev/null)

# Allow empty (shouldn't happen)
[ -z "$CMD" ] && exit 0

# Allow: docker commands (compose exec, compose up, compose down, etc.)
echo "$CMD" | grep -qE '^\s*docker\s' && exit 0

# Allow: git commands (for managing the sandbox repo itself)
echo "$CMD" | grep -qE '^\s*git\s' && exit 0

# Allow: chmod, ls, mkdir on host (basic file ops for setup)
echo "$CMD" | grep -qE '^\s*(chmod|ls|mkdir|cat|echo|which|brew)\s' && exit 0

# Block everything else
echo "BLOCKED: Run this command inside the Docker container instead:" >&2
echo "  docker compose -f __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/docker-compose.yml exec __SANDBOX_NAME__-sandbox bash -lc '$CMD'" >&2
exit 2
```

### File 6: CLAUDE.md

```markdown
# Claude Code Docker Sandbox

## Hooks (Automatic Enforcement)

Two PreToolUse hooks run before every Bash command:

1. **Auto-start** — runs `docker compose up -d` to ensure the container is alive
2. **Guard** — blocks any Bash command that isn't routed through `docker`/`git`/basic host ops

## CRITICAL: All Commands Run Inside Docker

This project is a Docker sandbox. **Every** Bash command you execute MUST run inside the container:

    docker compose -f __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/docker-compose.yml exec __SANDBOX_NAME__-sandbox bash -lc '<COMMAND>'

The `-l` flag is required so conda and PATH are initialized.

**Never** run project commands directly on the host.

## Path Mapping

| Host | Container |
|------|-----------|
| `__PROJECTS_DIR__/` | `/workspace/` |
| `__PROJECTS_DIR__/foo/` | `/workspace/foo/` |
| `__PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/` | `/workspace/__SANDBOX_NAME__-sandbox/` |

## Credentials & Access

| Method | Details |
|--------|---------|
| **SSH** | `ssh root@__HOST__ -p __SSH_PORT__` |
| **SSH Password** | `sandbox` |
| **Docker exec** | `docker compose exec __SANDBOX_NAME__-sandbox bash -l` |
| **Auth** | Host `~/.claude/` is mounted at `/root/.claude` (OAuth session shared) |
| **API Key (optional)** | Set `ANTHROPIC_API_KEY` in `.env` file |

## What's Inside the Container

- Ubuntu 24.04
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

    docker compose -f __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/docker-compose.yml up -d        # start
    docker compose -f __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/docker-compose.yml down          # stop
    docker compose -f __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/docker-compose.yml build --no-cache  # rebuild
```

### File 7: CONTAINER_CLAUDE.md

This file goes inside the container as `/workspace/CLAUDE.md` (copy it into the sandbox directory so it's visible at `/workspace/__SANDBOX_NAME__-sandbox/CONTAINER_CLAUDE.md`):

```markdown
# Claude Code — Container Sandbox

## Environment

You are running inside a Docker container (Ubuntu 24.04) with full root access.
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
```

### File 8: .gitignore

```
.env
.claude/
```

### File 9: README.md

```markdown
# Claude Code Docker Sandbox — __SANDBOX_NAME__

Isolated Ubuntu 24.04 container with Python, Conda, Node.js, and Claude Code pre-installed.

## Quick Start

    cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox
    ./start.sh          # Interactive menu
    ./start.sh claude   # Launch Claude Code directly
    ./start.sh bash     # Open a shell in the container

## Credentials & Access

| Method | Details |
|--------|---------|
| **SSH** | `ssh root@__HOST__ -p __SSH_PORT__` |
| **Password** | `sandbox` |
| **Docker exec** | `docker compose exec __SANDBOX_NAME__-sandbox bash -l` |

## Authentication

**OAuth (default):** The host's `~/.claude/` directory is mounted into the container at `/root/.claude`, so your existing login session is shared automatically.

**API key (optional):** Create a `.env` file with `ANTHROPIC_API_KEY=sk-ant-...` if you prefer API key auth.

## What's Installed

- **Ubuntu 24.04**
- **Python 3.11** via Miniconda (conda auto-activated)
- **Node.js 20**
- **Claude Code** (`@anthropic-ai/claude-code`)
- **Build tools:** build-essential, git, curl, wget, vim

## Persistent Volumes

Conda envs, conda packages, and pip cache stored in named Docker volumes — survive rebuilds.

## Commands

| Command | Description |
|---------|-------------|
| `./start.sh claude` | Launch Claude Code with `--dangerously-skip-permissions` |
| `./start.sh bash` | Interactive bash shell (conda activated) |
| `./start.sh stop` | Stop the container |
| `./start.sh rebuild` | Rebuild image from scratch (no cache) |
| `./start.sh status` | Show container status |
```

## Step 5: Set Permissions

```bash
ssh __USER__@__HOST__ "chmod +x __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/start.sh __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox/.claude/hooks/guard.sh"
```

## Step 6: Build the Docker Image

```bash
ssh __USER__@__HOST__ "cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox && docker compose build"
```

This takes several minutes on first build (downloads Ubuntu, Miniconda, Node.js, Claude Code).

## Step 7: Start and Verify

```bash
ssh __USER__@__HOST__ "cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox && docker compose up -d"
```

Verify all tools:

```bash
ssh __USER__@__HOST__ "cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox && docker compose exec __SANDBOX_NAME__-sandbox bash -lc 'python --version && node --version && conda --version && which claude'"
```

Expected output:
```
Python 3.11.x
v20.x.x
conda 2x.x.x
/usr/bin/claude
```

## Step 8: Print Summary

After successful verification, display:

```
Deployment complete!

  Sandbox:    __SANDBOX_NAME__-sandbox
  Host:       __USER__@__HOST__
  Directory:  __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox
  SSH Port:   __SSH_PORT__

  Usage:
    ssh __USER__@__HOST__
    cd __PROJECTS_DIR__/__SANDBOX_NAME__-sandbox
    ./start.sh claude      # Launch Claude Code
    ./start.sh bash        # Open a shell

  SSH directly into container:
    ssh root@__HOST__ -p __SSH_PORT__
    Password: sandbox
```

---

## Multi-User Deployment

To deploy sandboxes for multiple users on the same host, use **different names and different SSH ports**:

| User | `__SANDBOX_NAME__` | `__SSH_PORT__` | Directory |
|------|---------------------|----------------|-----------|
| yang | `yang` | `2222` | `__PROJECTS_DIR__/yang-sandbox/` |
| alice | `alice` | `2223` | `__PROJECTS_DIR__/alice-sandbox/` |
| bob | `bob` | `2224` | `__PROJECTS_DIR__/bob-sandbox/` |

Each sandbox gets its own container, own SSH port, and own set of persistent volumes. They all share the same `__PROJECTS_DIR__` mount at `/workspace/`.

## Automated Alternative

Instead of manually following these steps, use the `deploy_sandbox.py` script:

```bash
python3 deploy_sandbox.py --host __HOST__ --user __USER__ --password '__PASSWORD__' --name __SANDBOX_NAME__ --ssh-port __SSH_PORT__
```

The script automates all steps above (SSH test, Docker install, file creation, build, verify) in a single command.

---

## Key Design Decisions

- **Miniconda auto-arch** — `$(uname -m)` in the Dockerfile detects `aarch64` (ARM) vs `x86_64` (Intel/AMD) at build time
- **Conda TOS accept** — Miniconda requires accepting Terms of Service before using default channels; handled in Dockerfile
- **`bash -l`** — Login shell flag ensures conda is initialized via `.bashrc`
- **`~/.claude` mount** — Shares OAuth session from host; no re-authentication inside container
- **`--dangerously-skip-permissions`** — Used in `start.sh claude` mode since the container IS the sandbox
- **PreToolUse auto-start hook** — Ensures container is running before any Bash command; idempotent, always exits 0
- **PreToolUse guard hook** — Blocks non-Docker Bash commands (exit 2), forces Claude to route through `docker compose exec`
- **Named volumes** — conda envs/pkgs and pip cache persist across rebuilds
- **Zero-approval permissions** — all tools auto-approved; safe because guard hook + container isolation
