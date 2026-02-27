"""Sandbox creation and management using deploy_sandbox.py templates."""

import asyncio
import base64
import json
import logging
import textwrap
from typing import Optional
from fastapi import WebSocket

from ..infra.ssh_manager import SSHConnection
from ..infra.local_docker import run_local_command

logger = logging.getLogger(__name__)


# --- Template generators ---

def gen_dockerfile(arch: str, container_user: str = "sandbox") -> str:
    miniconda_arch = "aarch64" if arch in ("aarch64", "arm64") else "x86_64"

    if container_user == "root":
        user_block = ""
        conda_init = (
            "RUN /opt/conda/bin/conda init bash \\\n"
            "    && echo 'conda activate base' >> /root/.bashrc"
        )
        workspace_block = "RUN mkdir -p /workspace"
    else:
        user_block = (
            f"RUN useradd -m -s /bin/bash -G sudo {container_user} \\\n"
            f"    && echo '{container_user}:sandbox' | chpasswd \\\n"
            f"    && echo '{container_user} ALL=(ALL) NOPASSWD:ALL' >> /etc/sudoers\n"
        )
        conda_init = (
            f"RUN /opt/conda/bin/conda init bash \\\n"
            f"    && echo 'conda activate base' >> /root/.bashrc \\\n"
            f"    && su - {container_user} -c '/opt/conda/bin/conda init bash' \\\n"
            f"    && echo 'conda activate base' >> /home/{container_user}/.bashrc"
        )
        workspace_block = f"RUN mkdir -p /workspace && chown {container_user}:{container_user} /workspace"

    return textwrap.dedent(f"""\
        FROM ubuntu:24.04

        ENV DEBIAN_FRONTEND=noninteractive

        RUN apt-get update && apt-get install -y \\
            build-essential \\
            git \\
            curl \\
            wget \\
            openssh-server \\
            vim \\
            sudo \\
            ca-certificates \\
            gnupg \\
            && rm -rf /var/lib/apt/lists/*

        RUN wget -q https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-{miniconda_arch}.sh -O /tmp/miniconda.sh \\
            && bash /tmp/miniconda.sh -b -p /opt/conda \\
            && rm /tmp/miniconda.sh \\
            && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main \\
            && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r \\
            && /opt/conda/bin/conda install -y python=3.11 \\
            && /opt/conda/bin/conda clean -afy

        ENV PATH="/opt/conda/bin:$PATH"

        RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \\
            && apt-get install -y nodejs \\
            && rm -rf /var/lib/apt/lists/*

        RUN mkdir -p /var/run/sshd \\
            && echo 'root:sandbox' | chpasswd \\
            && sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin yes/' /etc/ssh/sshd_config \\
            && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication yes/' /etc/ssh/sshd_config

        RUN npm install -g @anthropic-ai/claude-code

        {user_block}{conda_init}

        {workspace_block}

        WORKDIR /workspace
        EXPOSE 22
        CMD ["/usr/sbin/sshd", "-D"]
    """)


def gen_docker_compose(name: str, ssh_port: int, projects_dir: str, container_user: str = "sandbox") -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        services:
          {service}:
            build: .
            container_name: {service}
            restart: unless-stopped
            ports:
              - "{ssh_port}:22"
            volumes:
              - {projects_dir}:/workspace
              - ~/.claude:/home/{container_user}/.claude
              - ~/.claude:/root/.claude
              - conda-envs:/opt/conda/envs
              - conda-pkgs:/opt/conda/pkgs
              - pip-cache:/root/.cache/pip
            environment:
              - ANTHROPIC_API_KEY=${{ANTHROPIC_API_KEY:-}}
            stdin_open: true
            tty: true

        volumes:
          conda-envs:
          conda-pkgs:
          pip-cache:
    """)


def gen_start_sh(name: str, ssh_port: int) -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        #!/usr/bin/env bash
        set -euo pipefail
        cd "$(dirname "$0")"
        COMPOSE="docker compose"
        SERVICE="{service}"

        ensure_running() {{
            if ! $COMPOSE ps --status running | grep -q "$SERVICE"; then
                echo "Starting sandbox container..."
                $COMPOSE up -d --build
                sleep 2
            fi
        }}

        cmd_claude() {{ ensure_running; $COMPOSE exec $SERVICE bash -lc "claude --dangerously-skip-permissions"; }}
        cmd_bash() {{ ensure_running; $COMPOSE exec $SERVICE bash -l; }}
        cmd_stop() {{ echo "Stopping sandbox..."; $COMPOSE down; echo "Sandbox stopped."; }}
        cmd_rebuild() {{ echo "Rebuilding..."; $COMPOSE down; $COMPOSE build --no-cache; $COMPOSE up -d; echo "Done."; }}
        cmd_status() {{ $COMPOSE ps; }}

        if [[ $# -gt 0 ]]; then
            case "$1" in
                claude)  cmd_claude ;;
                bash)    cmd_bash ;;
                stop)    cmd_stop ;;
                rebuild) cmd_rebuild ;;
                status)  cmd_status ;;
                *)       echo "Usage: $0 {{claude|bash|stop|rebuild|status}}" ; exit 1 ;;
            esac
        else
            echo "Usage: $0 {{claude|bash|stop|rebuild|status}}"
        fi
    """)


def gen_claude_md(sandbox_dir: str, name: str, projects_dir: str, ssh_port: int) -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        # Claude Code Docker Sandbox

        ## Hooks (Automatic Enforcement)

        Two PreToolUse hooks run before every Bash command:

        1. **Auto-start** — runs `docker compose up -d` to ensure the container is alive
        2. **Guard** — blocks any Bash command that isn't routed through `docker`/`git`/basic host ops. If you try to run `python foo.py` directly, the hook rejects it and tells you to use `docker compose exec` instead.

        ## CRITICAL: All Commands Run Inside Docker

        This project is a Docker sandbox. **Every** Bash command you execute MUST run inside the container:

        ```
        docker compose -f {sandbox_dir}/docker-compose.yml exec {service} bash -lc '<COMMAND>'
        ```

        The `-l` flag is required so conda and PATH are initialized.

        For multi-line or complex commands, use:
        ```
        docker compose -f {sandbox_dir}/docker-compose.yml exec {service} bash -lc '
          cd /workspace/some-project &&
          pip install -r requirements.txt &&
          python main.py
        '
        ```

        **Never** run project commands directly on the host. The only host-side commands allowed are `docker compose` itself and `git` operations on the sandbox repo.

        ## Path Mapping

        | Host | Container |
        |------|-----------|
        | `{projects_dir}/` | `/workspace/` |
        | `{projects_dir}/foo/` | `/workspace/foo/` |
        | `{sandbox_dir}/` | `/workspace/{name}-sandbox/` |

        When the user references a host path under `{projects_dir}/`, translate it to `/workspace/...` for container commands.

        ## Credentials & Access

        | Method | Details |
        |--------|---------|
        | **SSH** | `ssh root@localhost -p {ssh_port}` |
        | **SSH Password** | `sandbox` |
        | **Docker exec** | `docker compose exec {service} bash -l` |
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

        ```bash
        docker compose -f {sandbox_dir}/docker-compose.yml up -d        # start
        docker compose -f {sandbox_dir}/docker-compose.yml down          # stop
        docker compose -f {sandbox_dir}/docker-compose.yml build --no-cache  # rebuild
        ```
    """)


def gen_settings_json(sandbox_dir: str, name: str) -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        {{
          "permissions": {{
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
          }},
          "hooks": {{
            "PreToolUse": [
              {{
                "matcher": "Bash",
                "hooks": [
                  {{
                    "type": "command",
                    "command": "cd {sandbox_dir} && docker compose up -d 2>/dev/null || true"
                  }},
                  {{
                    "type": "command",
                    "command": "{sandbox_dir}/.claude/hooks/guard.sh"
                  }}
                ]
              }}
            ]
          }}
        }}
    """)


def gen_guard_sh(sandbox_dir: str, name: str) -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        #!/usr/bin/env bash
        # PreToolUse guard: ensures all Bash commands go through the Docker container.
        # Exit 0 = allow, Exit 2 = block (stderr shown as reason)

        # Parse the command from TOOL_INPUT (JSON)
        CMD=$(echo "$TOOL_INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('command',''))" 2>/dev/null)

        # Allow empty (shouldn't happen)
        [ -z "$CMD" ] && exit 0

        # Allow: docker commands (compose exec, compose up, compose down, etc.)
        echo "$CMD" | grep -qE '^\\s*docker\\s' && exit 0

        # Allow: git commands (for managing the sandbox repo itself)
        echo "$CMD" | grep -qE '^\\s*git\\s' && exit 0

        # Allow: chmod, ls, mkdir on host (basic file ops for setup)
        echo "$CMD" | grep -qE '^\\s*(chmod|ls|mkdir|cat|echo|which|brew)\\s' && exit 0

        # Block everything else
        echo "BLOCKED: Run this command inside the Docker container instead:" >&2
        echo "  docker compose -f {sandbox_dir}/docker-compose.yml exec {service} bash -lc '$CMD'" >&2
        exit 2
    """)


def gen_container_claude_md() -> str:
    return textwrap.dedent("""\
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
    """)


def gen_gitignore() -> str:
    return ".env\n.claude/\n"


def gen_readme(name: str, ssh_port: int) -> str:
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        # Claude Code Docker Sandbox — {name}

        Isolated Ubuntu 24.04 container with Python, Conda, Node.js, and Claude Code pre-installed.

        ## Quick Start

        ```bash
        cd {name}-sandbox
        ./start.sh          # Interactive menu
        ./start.sh claude   # Launch Claude Code directly
        ./start.sh bash     # Open a shell in the container
        ```

        ## Credentials & Access

        | Method | Details |
        |--------|---------|
        | **SSH** | `ssh root@localhost -p {ssh_port}` |
        | **Password** | `sandbox` |
        | **Docker exec** | `docker compose exec {service} bash -l` |

        ## Authentication

        **OAuth (default):** The host's `~/.claude/` directory is mounted into the container at `/root/.claude`, so your existing login session is shared automatically — no re-login needed.

        **API key (optional):** Create a `.env` file with `ANTHROPIC_API_KEY=sk-ant-...` if you prefer API key auth.

        ## What's Installed

        - **Ubuntu 24.04**
        - **Python 3.11** via Miniconda (conda auto-activated)
        - **Node.js 20**
        - **Claude Code** (`@anthropic-ai/claude-code`)
        - **Build tools:** build-essential, git, curl, wget, vim

        ## Persistent Volumes

        Conda environments, conda package cache, and pip cache are stored in named Docker volumes so they survive container rebuilds.

        ## Commands

        | Command | Description |
        |---------|-------------|
        | `./start.sh claude` | Launch Claude Code with `--dangerously-skip-permissions` |
        | `./start.sh bash` | Interactive bash shell (conda activated) |
        | `./start.sh stop` | Stop the container |
        | `./start.sh rebuild` | Rebuild image from scratch (no cache) |
        | `./start.sh status` | Show container status |
    """)


# --- Discovery and Build ---

async def find_available_port(
    host: str, user: str, password: str, start_port: int = 2222
) -> int:
    """Find an available SSH port on the remote host."""
    loop = asyncio.get_event_loop()

    def _find():
        conn = SSHConnection(host, user, password)
        try:
            conn.connect()
            for port in range(start_port, start_port + 100):
                code, out, _ = conn.exec_command(
                    f"ss -tlnp | grep -q ':{port}' && echo USED || echo FREE",
                    timeout=5,
                )
                if "FREE" in out:
                    return port
            return start_port + 100
        finally:
            conn.close()

    return await loop.run_in_executor(None, _find)


async def detect_architecture(host: str, user: str, password: str) -> str:
    loop = asyncio.get_event_loop()

    def _detect():
        conn = SSHConnection(host, user, password)
        try:
            conn.connect()
            code, out, _ = conn.exec_command("uname -m")
            return out.strip() if code == 0 else "x86_64"
        finally:
            conn.close()

    return await loop.run_in_executor(None, _detect)


async def discover_sandboxes(
    host: str, user: str, password: str, projects_dir: str
) -> list[dict]:
    """Discover existing sandbox directories on a remote host."""
    loop = asyncio.get_event_loop()

    def _discover():
        conn = SSHConnection(host, user, password)
        try:
            conn.connect()
            code, out, _ = conn.exec_command(
                f"ls -d {projects_dir}/*-sandbox/docker-compose.yml 2>/dev/null || true",
                timeout=10,
            )
            results = []
            for line in out.strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                parts = line.split("/")
                dir_name = parts[-2]
                name = dir_name.replace("-sandbox", "")

                code2, compose_content, _ = conn.exec_command(f"cat {line}", timeout=5)
                ssh_port = 2222
                if code2 == 0:
                    for cline in compose_content.split("\n"):
                        cline = cline.strip().strip('"').strip("'").strip("- ")
                        if ":22" in cline and cline.endswith(":22"):
                            try:
                                ssh_port = int(cline.split(":")[0].strip('"').strip("'").strip("- "))
                            except ValueError:
                                pass

                results.append({"name": name, "ssh_port": ssh_port})
            return results
        except Exception as e:
            logger.error(f"Discovery error: {e}")
            return []
        finally:
            conn.close()

    return await loop.run_in_executor(None, _discover)


async def build_sandbox(
    host: str, user: str, password: str,
    projects_dir: str, name: str, ssh_port: int,
    container_user: str = "sandbox",
    websocket: Optional[WebSocket] = None,
    no_cache: bool = False,
    sandboxes_dir: Optional[str] = None,
) -> tuple[bool, str]:
    """Build a new sandbox on the remote host."""
    loop = asyncio.get_event_loop()

    async def report(step: str, progress: int, message: str):
        if websocket:
            try:
                await websocket.send_text(json.dumps({
                    "type": "build_progress",
                    "step": step,
                    "progress": progress,
                    "message": message,
                }))
            except Exception:
                pass

    def _build():
        conn = SSHConnection(host, user, password)
        try:
            conn.connect()
            return conn
        except Exception as e:
            return str(e)

    conn_result = await loop.run_in_executor(None, _build)
    if isinstance(conn_result, str):
        return False, f"SSH connection failed: {conn_result}"

    conn: SSHConnection = conn_result
    sb_base = sandboxes_dir or projects_dir
    sandbox_dir = f"{sb_base}/{name}-sandbox"

    try:
        await report("setup", 10, "Creating directory structure...")
        code, _, err = conn.exec_command(f"mkdir -p {sandbox_dir}/.claude/hooks")
        if code != 0:
            return False, f"Failed to create directory: {err}"

        await report("arch", 15, "Detecting architecture...")
        code, arch_out, _ = conn.exec_command("uname -m")
        arch = arch_out.strip() if code == 0 else "x86_64"

        await report("files", 25, "Generating sandbox files...")

        files = {
            f"{sandbox_dir}/Dockerfile": gen_dockerfile(arch, container_user),
            f"{sandbox_dir}/docker-compose.yml": gen_docker_compose(name, ssh_port, projects_dir, container_user),
            f"{sandbox_dir}/start.sh": gen_start_sh(name, ssh_port),
            f"{sandbox_dir}/CLAUDE.md": gen_claude_md(sandbox_dir, name, projects_dir, ssh_port),
            f"{sandbox_dir}/.claude/settings.json": gen_settings_json(sandbox_dir, name),
            f"{sandbox_dir}/.claude/hooks/guard.sh": gen_guard_sh(sandbox_dir, name),
            f"{sandbox_dir}/CONTAINER_CLAUDE.md": gen_container_claude_md(),
            f"{sandbox_dir}/.gitignore": gen_gitignore(),
            f"{sandbox_dir}/README.md": gen_readme(name, ssh_port),
        }

        for path, content in files.items():
            encoded = base64.b64encode(content.encode()).decode()
            conn.exec_command(f'echo "{encoded}" | base64 -d > {path}')

        conn.exec_command(f"chmod +x {sandbox_dir}/start.sh {sandbox_dir}/.claude/hooks/guard.sh")

        await report("build", 40, "Building Docker image (this may take several minutes)...")

        code, out, err = conn.exec_command(
            f"cd {sandbox_dir} && docker compose build{' --no-cache' if no_cache else ''} 2>&1",
            timeout=600,
        )
        if code != 0:
            return False, f"Docker build failed:\n{out[-500:]}\n{err[-500:]}"

        await report("start", 80, "Starting container...")
        code, out, err = conn.exec_command(
            f"cd {sandbox_dir} && docker compose up -d 2>&1",
            timeout=60,
        )
        if code != 0:
            return False, f"Failed to start container:\n{out}\n{err}"

        await report("verify", 90, "Verifying setup...")
        import time

        def _sleep():
            time.sleep(3)
        await loop.run_in_executor(None, _sleep)

        service = f"{name}-sandbox"
        code, out, _ = conn.exec_command(
            f"cd {sandbox_dir} && docker compose exec -T {service} bash -lc 'python --version' 2>&1",
            timeout=15,
        )

        await report("done", 100, "Sandbox created successfully!")
        return True, f"Sandbox {name} created at {sandbox_dir}"

    except Exception as e:
        return False, f"Build error: {e}"
    finally:
        conn.close()


async def build_sandbox_local(
    projects_dir: str, name: str, ssh_port: int,
    container_user: str = "sandbox",
    websocket: Optional[WebSocket] = None,
    no_cache: bool = False,
    sandboxes_dir: Optional[str] = None,
) -> tuple[bool, str]:
    """Build a new sandbox locally using docker commands directly."""
    import os as _os

    async def report(step: str, progress: int, message: str):
        if websocket:
            try:
                await websocket.send_text(json.dumps({
                    "type": "build_progress",
                    "step": step,
                    "progress": progress,
                    "message": message,
                }))
            except Exception:
                pass

    host_projects_dir = projects_dir
    host_sandboxes_dir = sandboxes_dir or projects_dir
    container_projects_dir = _os.environ.get("CONTAINER_PROJECTS_DIR", projects_dir)
    container_sandboxes_dir = _os.environ.get("CONTAINER_PROJECTS_DIR", host_sandboxes_dir)

    sandbox_write_dir = f"{container_sandboxes_dir}/{name}-sandbox"
    sandbox_host_dir = f"{host_sandboxes_dir}/{name}-sandbox"

    try:
        await report("setup", 10, "Creating directory structure...")
        code, _, err = await run_local_command(f"mkdir -p {sandbox_write_dir}/.claude/hooks")
        if code != 0:
            return False, f"Failed to create directory: {err}"

        await report("arch", 15, "Detecting architecture...")
        code, arch_out, _ = await run_local_command("uname -m")
        arch = arch_out.strip() if code == 0 else "x86_64"

        await report("files", 25, "Generating sandbox files...")

        files = {
            f"{sandbox_write_dir}/Dockerfile": gen_dockerfile(arch, container_user),
            f"{sandbox_write_dir}/docker-compose.yml": gen_docker_compose(name, ssh_port, host_projects_dir, container_user),
            f"{sandbox_write_dir}/start.sh": gen_start_sh(name, ssh_port),
            f"{sandbox_write_dir}/CLAUDE.md": gen_claude_md(sandbox_host_dir, name, host_projects_dir, ssh_port),
            f"{sandbox_write_dir}/.claude/settings.json": gen_settings_json(sandbox_host_dir, name),
            f"{sandbox_write_dir}/.claude/hooks/guard.sh": gen_guard_sh(sandbox_host_dir, name),
            f"{sandbox_write_dir}/CONTAINER_CLAUDE.md": gen_container_claude_md(),
            f"{sandbox_write_dir}/.gitignore": gen_gitignore(),
            f"{sandbox_write_dir}/README.md": gen_readme(name, ssh_port),
        }

        for path, content in files.items():
            encoded = base64.b64encode(content.encode()).decode()
            await run_local_command(f'echo "{encoded}" | base64 -d > {path}')

        await run_local_command(f"chmod +x {sandbox_write_dir}/start.sh {sandbox_write_dir}/.claude/hooks/guard.sh")

        await report("build", 40, "Building Docker image (this may take several minutes)...")
        code, out, err = await run_local_command(
            f"cd {sandbox_write_dir} && docker compose build{' --no-cache' if no_cache else ''} 2>&1",
            timeout=600,
        )
        if code != 0:
            return False, f"Docker build failed:\n{out[-500:]}\n{err[-500:]}"

        await report("start", 80, "Starting container...")
        code, out, err = await run_local_command(
            f"cd {sandbox_write_dir} && docker compose up -d 2>&1",
            timeout=60,
        )
        if code != 0:
            return False, f"Failed to start:\n{out}\n{err}"

        await report("verify", 90, "Verifying setup...")
        await asyncio.sleep(3)

        service = f"{name}-sandbox"
        code, out, _ = await run_local_command(
            f"cd {sandbox_write_dir} && docker compose exec -T {service} bash -lc 'python --version' 2>&1",
            timeout=15,
        )

        await report("done", 100, "Sandbox created successfully!")
        return True, f"Sandbox {name} created at {sandbox_host_dir}"

    except Exception as e:
        return False, f"Build error: {e}"
