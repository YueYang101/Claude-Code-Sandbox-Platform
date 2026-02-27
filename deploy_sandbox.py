#!/usr/bin/env python3
"""
Claude Code Docker Sandbox — Remote Deployment Script

Single-file, zero-dependency (Python 3 stdlib only) script that SSHs to a
target machine, installs Docker if needed, creates all sandbox files, builds
the image, starts the container, and verifies the setup.

Usage:
    python3 deploy_sandbox.py --host 192.168.8.198 --user lc --password 'iop[]' --name yang
    python3 deploy_sandbox.py --host 192.168.8.198 --user lc --name alice --ssh-port 2223
    python3 deploy_sandbox.py          # interactive prompts
"""

import argparse
import getpass
import os
import shutil
import subprocess
import sys
import textwrap

# ---------------------------------------------------------------------------
# ANSI colours
# ---------------------------------------------------------------------------
_NO_COLOR = os.environ.get("NO_COLOR")

def _c(code, text):
    if _NO_COLOR or not sys.stdout.isatty():
        return text
    return f"\033[{code}m{text}\033[0m"

def green(t):  return _c("32", t)
def yellow(t): return _c("33", t)
def red(t):    return _c("31", t)
def cyan(t):   return _c("36", t)
def bold(t):   return _c("1", t)

def info(msg):    print(f"{cyan('>>>')} {msg}")
def ok(msg):      print(f"{green('  ✓')} {msg}")
def warn(msg):    print(f"{yellow('  !')} {msg}")
def err(msg):     print(f"{red('  ✗')} {msg}")
def banner(msg):  print(f"\n{bold(green('=' * 60))}\n  {bold(msg)}\n{bold(green('=' * 60))}")

# ---------------------------------------------------------------------------
# SSH helpers
# ---------------------------------------------------------------------------

def _have_sshpass():
    return shutil.which("sshpass") is not None

def ssh_cmd(cfg, command, capture=False, check=True):
    """Run a command on the remote host via SSH."""
    ssh_base = ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=10"]
    target = f"{cfg['user']}@{cfg['host']}"

    if cfg.get("password") and _have_sshpass():
        full = ["sshpass", f"-p{cfg['password']}"] + ssh_base + [target, command]
    else:
        full = ssh_base + [target, command]

    kwargs = dict(check=check)
    if capture:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
        kwargs["text"] = True

    return subprocess.run(full, **kwargs)

def ssh_write_file(cfg, remote_path, content):
    """Write content to a file on the remote host."""
    # Use heredoc via ssh to avoid quoting issues
    escaped = content.replace("\\", "\\\\").replace("$", "\\$").replace("`", "\\`")
    command = f'cat > {remote_path} << \'SANDBOX_EOF\'\n{content}\nSANDBOX_EOF'
    ssh_cmd(cfg, command)

def ssh_write_file_base64(cfg, remote_path, content):
    """Write content via base64 to avoid all quoting problems."""
    import base64
    encoded = base64.b64encode(content.encode()).decode()
    ssh_cmd(cfg, f'echo "{encoded}" | base64 -d > {remote_path}')

# ---------------------------------------------------------------------------
# Template files
# ---------------------------------------------------------------------------

def gen_dockerfile(arch, container_user="sandbox"):
    """Generate Dockerfile content. arch = aarch64 | x86_64."""
    miniconda_arch = "aarch64" if arch == "aarch64" else "x86_64"
    arch_label = "arm64 / Apple Silicon" if arch == "aarch64" else "x86_64 / AMD64"
    return textwrap.dedent(f"""\
        FROM ubuntu:24.04

        ENV DEBIAN_FRONTEND=noninteractive

        # Layer 1: System packages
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

        # Layer 2: Miniconda ({arch_label})
        RUN wget -q https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-{miniconda_arch}.sh -O /tmp/miniconda.sh \\
            && bash /tmp/miniconda.sh -b -p /opt/conda \\
            && rm /tmp/miniconda.sh \\
            && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/main \\
            && /opt/conda/bin/conda tos accept --override-channels --channel https://repo.anaconda.com/pkgs/r \\
            && /opt/conda/bin/conda install -y python=3.11 \\
            && /opt/conda/bin/conda clean -afy

        ENV PATH="/opt/conda/bin:$PATH"

        # Layer 3: Node.js 20 via NodeSource
        RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \\
            && apt-get install -y nodejs \\
            && rm -rf /var/lib/apt/lists/*

        # Layer 4: SSH config
        RUN mkdir -p /var/run/sshd \\
            && echo 'root:sandbox' | chpasswd \\
            && sed -i 's/#PermitRootLogin prohibit-password/PermitRootLogin yes/' /etc/ssh/sshd_config \\
            && sed -i 's/#PasswordAuthentication yes/PasswordAuthentication yes/' /etc/ssh/sshd_config

        # Layer 5: Claude Code
        RUN npm install -g @anthropic-ai/claude-code

        # Layer 6: Non-root user (claude --dangerously-skip-permissions requires non-root)
        RUN useradd -m -s /bin/bash -G sudo {container_user} \\
            && echo '{container_user}:sandbox' | chpasswd \\
            && echo '{container_user} ALL=(ALL) NOPASSWD:ALL' >> /etc/sudoers

        # Layer 7: Shell profile — conda init + auto-activate base
        RUN /opt/conda/bin/conda init bash \\
            && echo 'conda activate base' >> /root/.bashrc \\
            && su - {container_user} -c '/opt/conda/bin/conda init bash' \\
            && echo 'conda activate base' >> /home/{container_user}/.bashrc

        RUN mkdir -p /workspace && chown {container_user}:{container_user} /workspace

        WORKDIR /workspace
        EXPOSE 22
        CMD ["/usr/sbin/sshd", "-D"]
    """)


def gen_docker_compose(name, ssh_port, projects_dir, container_user="sandbox"):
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


def gen_start_sh(name, ssh_port):
    service = f"{name}-sandbox"
    return textwrap.dedent(f"""\
        #!/usr/bin/env bash
        set -euo pipefail

        cd "$(dirname "$0")"

        COMPOSE="docker compose"
        SERVICE="{service}"

        # Ensure image is built and container is running
        ensure_running() {{
            if ! $COMPOSE ps --status running | grep -q "$SERVICE"; then
                echo "Starting sandbox container..."
                $COMPOSE up -d --build
                sleep 2
            fi
        }}

        cmd_claude() {{
            ensure_running
            $COMPOSE exec $SERVICE bash -lc "claude --dangerously-skip-permissions"
        }}

        cmd_bash() {{
            ensure_running
            $COMPOSE exec $SERVICE bash -l
        }}

        cmd_stop() {{
            echo "Stopping sandbox..."
            $COMPOSE down
            echo "Sandbox stopped."
        }}

        cmd_rebuild() {{
            echo "Rebuilding sandbox image..."
            $COMPOSE down
            $COMPOSE build --no-cache
            $COMPOSE up -d
            echo "Sandbox rebuilt and running."
        }}

        cmd_status() {{
            $COMPOSE ps
        }}

        show_menu() {{
            echo ""
            echo "Claude Code Docker Sandbox ({name})"
            echo "==========================================="
            echo ""
            echo "  1) claude  — Launch Claude Code (--dangerously-skip-permissions)"
            echo "  2) bash    — Open a bash shell in the container"
            echo "  3) stop    — Stop the sandbox container"
            echo "  4) rebuild — Rebuild image from scratch (no cache)"
            echo "  5) status  — Show container status"
            echo "  6) exit    — Quit this menu"
            echo ""
            echo "  SSH access: ssh root@localhost -p {ssh_port}  (password: sandbox)"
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
        }}

        # Direct CLI usage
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
            show_menu
        fi
    """)


def gen_settings_json(sandbox_dir, name):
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


def gen_guard_sh(sandbox_dir, name):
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


def gen_claude_md(sandbox_dir, name, projects_dir, ssh_port):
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


def gen_container_claude_md():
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


def gen_gitignore():
    return ".env\n.claude/\n"


def gen_readme(name, ssh_port):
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


# ---------------------------------------------------------------------------
# Deployment steps
# ---------------------------------------------------------------------------

def step_test_ssh(cfg):
    banner("Step 1: Testing SSH connectivity")
    try:
        r = ssh_cmd(cfg, "echo OK", capture=True)
        if r.stdout.strip() == "OK":
            ok(f"Connected to {cfg['user']}@{cfg['host']}")
            return True
    except subprocess.CalledProcessError:
        pass
    except FileNotFoundError:
        err("ssh command not found — install OpenSSH")
        return False
    err(f"Cannot reach {cfg['user']}@{cfg['host']}")
    return False


def step_install_docker(cfg):
    banner("Step 2: Checking / installing Docker")
    r = ssh_cmd(cfg, "docker --version 2>/dev/null", capture=True, check=False)
    if r.returncode == 0:
        ok(f"Docker already installed: {r.stdout.strip()}")
        # Also check docker compose
        r2 = ssh_cmd(cfg, "docker compose version 2>/dev/null", capture=True, check=False)
        if r2.returncode == 0:
            ok(f"Docker Compose: {r2.stdout.strip()}")
        return True

    info("Docker not found — installing via official apt repo…")
    install_script = textwrap.dedent("""\
        set -e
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
        echo "DOCKER_INSTALL_OK"
    """)
    r = ssh_cmd(cfg, install_script, capture=True, check=False)
    if "DOCKER_INSTALL_OK" in (r.stdout or ""):
        ok("Docker installed successfully")
        # Verify with newgrp or sudo
        r2 = ssh_cmd(cfg, "sudo docker --version", capture=True, check=False)
        if r2.returncode == 0:
            ok(r2.stdout.strip())
        return True
    else:
        err("Docker installation failed")
        if r.stderr:
            print(r.stderr[:500])
        return False


def step_create_files(cfg):
    banner("Step 3: Creating sandbox files")
    name = cfg["name"]
    projects_dir = cfg["projects_dir"]
    ssh_port = cfg["ssh_port"]
    sandbox_dir = f"{projects_dir}/{name}-sandbox"

    # Detect remote architecture
    r = ssh_cmd(cfg, "uname -m", capture=True, check=False)
    arch = r.stdout.strip() if r.returncode == 0 else "x86_64"
    info(f"Remote architecture: {arch}")

    # Create directory structure
    ssh_cmd(cfg, f"mkdir -p {sandbox_dir}/.claude/hooks")
    ok(f"Directory: {sandbox_dir}/")

    # Generate all files
    container_user = cfg.get("container_user", "sandbox")
    files = {
        f"{sandbox_dir}/Dockerfile": gen_dockerfile(arch, container_user),
        f"{sandbox_dir}/docker-compose.yml": gen_docker_compose(name, ssh_port, projects_dir, container_user),
        f"{sandbox_dir}/start.sh": gen_start_sh(name, ssh_port),
        f"{sandbox_dir}/.claude/settings.json": gen_settings_json(sandbox_dir, name),
        f"{sandbox_dir}/.claude/hooks/guard.sh": gen_guard_sh(sandbox_dir, name),
        f"{sandbox_dir}/CLAUDE.md": gen_claude_md(sandbox_dir, name, projects_dir, ssh_port),
        f"{sandbox_dir}/CONTAINER_CLAUDE.md": gen_container_claude_md(),
        f"{sandbox_dir}/.gitignore": gen_gitignore(),
        f"{sandbox_dir}/README.md": gen_readme(name, ssh_port),
    }

    for path, content in files.items():
        ssh_write_file_base64(cfg, path, content)
        ok(f"Written: {path}")

    # Make scripts executable
    ssh_cmd(cfg, f"chmod +x {sandbox_dir}/start.sh {sandbox_dir}/.claude/hooks/guard.sh")
    ok("Made start.sh and guard.sh executable")

    return True


def step_build_image(cfg, force=False):
    banner("Step 4: Building Docker image")
    name = cfg["name"]
    sandbox_dir = f"{cfg['projects_dir']}/{name}-sandbox"
    service = f"{name}-sandbox"

    if not force:
        # Check if image already exists
        r = ssh_cmd(cfg, f"docker images --format '{{{{.Repository}}}}' | grep -q '{sandbox_dir}' && echo EXISTS || echo MISSING",
                     capture=True, check=False)
        # A more reliable check: see if compose can find the image
        r = ssh_cmd(cfg, f"cd {sandbox_dir} && docker compose images 2>/dev/null | grep -q '{service}' && echo EXISTS || echo MISSING",
                     capture=True, check=False)
        if "EXISTS" in (r.stdout or "") and not force:
            ok("Image already exists (use --force to rebuild)")
            return True

    info("Building Docker image (this may take several minutes)…")
    no_cache = "--no-cache" if force else ""
    r = ssh_cmd(cfg, f"cd {sandbox_dir} && docker compose build {no_cache} 2>&1",
                capture=True, check=False)
    if r.returncode == 0:
        ok("Docker image built successfully")
        return True
    else:
        err("Build failed")
        # Print last 20 lines of output
        lines = (r.stdout or "").strip().split("\n")
        for line in lines[-20:]:
            print(f"    {line}")
        return False


def step_start_and_verify(cfg):
    banner("Step 5: Starting container & verifying")
    name = cfg["name"]
    sandbox_dir = f"{cfg['projects_dir']}/{name}-sandbox"
    service = f"{name}-sandbox"

    info("Starting container…")
    r = ssh_cmd(cfg, f"cd {sandbox_dir} && docker compose up -d 2>&1", capture=True, check=False)
    if r.returncode != 0:
        err("Failed to start container")
        print(r.stdout or "")
        print(r.stderr or "")
        return False
    ok("Container started")

    # Wait a moment for sshd to be ready
    import time
    time.sleep(2)

    # Verify tools inside container (run as the non-root user)
    container_user = cfg.get("container_user", "sandbox")
    checks = [
        ("Python", "python --version 2>&1"),
        ("Node.js", "node --version 2>&1"),
        ("Conda",  "conda --version 2>&1"),
        ("Claude", "which claude 2>&1"),
        ("Workspace mount", "ls /workspace/ 2>&1 | head -5"),
        ("Claude auth", f"ls /home/{container_user}/.claude/ 2>&1 | head -3"),
    ]

    all_ok = True
    for label, cmd in checks:
        r = ssh_cmd(cfg, f"cd {sandbox_dir} && docker compose exec -T -u {container_user} {service} bash -lc \"{cmd}\"",
                    capture=True, check=False)
        output = (r.stdout or "").strip()
        if r.returncode == 0 and output:
            ok(f"{label}: {output.split(chr(10))[0]}")
        else:
            warn(f"{label}: could not verify")
            all_ok = False

    return all_ok


def print_summary(cfg):
    banner("Deployment Complete!")
    name = cfg["name"]
    sandbox_dir = f"{cfg['projects_dir']}/{name}-sandbox"
    service = f"{name}-sandbox"
    ssh_port = cfg["ssh_port"]
    host = cfg["host"]

    print(f"""
  {bold('Sandbox:')}        {name}-sandbox
  {bold('Host:')}           {cfg['user']}@{host}
  {bold('Directory:')}      {sandbox_dir}
  {bold('Container:')}      {service}
  {bold('SSH Port:')}       {ssh_port}

  {bold(cyan('--- Usage ---'))}

  {bold('SSH into server, then use start.sh:')}
    ssh {cfg['user']}@{host}
    cd {sandbox_dir}
    ./start.sh claude      # Launch Claude Code
    ./start.sh bash        # Open a shell

  {bold('SSH directly into the container:')}
    ssh root@{host} -p {ssh_port}
    Password: sandbox

  {bold('Remote docker commands:')}
    ssh {cfg['user']}@{host} "cd {sandbox_dir} && docker compose exec {service} bash -lc 'python --version'"

  {bold('Stop / restart:')}
    ssh {cfg['user']}@{host} "cd {sandbox_dir} && docker compose down"
    ssh {cfg['user']}@{host} "cd {sandbox_dir} && docker compose up -d"

  {bold(cyan('--- Multi-user ---'))}

  Deploy another sandbox on a different port:
    python3 deploy_sandbox.py --host {host} --user {cfg['user']} --name bob --ssh-port {int(ssh_port)+1}
""")


# ---------------------------------------------------------------------------
# CLI & main
# ---------------------------------------------------------------------------

def parse_args():
    p = argparse.ArgumentParser(
        description="Deploy a Claude Code Docker Sandbox to a remote machine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python3 deploy_sandbox.py --host 192.168.8.198 --user lc --password 'iop[]' --name yang
              python3 deploy_sandbox.py --host 192.168.8.198 --user lc --name alice --ssh-port 2223
              python3 deploy_sandbox.py   # interactive prompts
        """),
    )
    p.add_argument("--host", help="Target machine hostname or IP")
    p.add_argument("--user", help="SSH username on the target")
    p.add_argument("--password", help="SSH password (optional — will use ssh keys or prompt)")
    p.add_argument("--name", help="Sandbox name (e.g. yang, alice, bob)")
    p.add_argument("--ssh-port", default="2222", help="Container SSH port on host (default: 2222)")
    p.add_argument("--container-user", default="sandbox", help="Non-root username inside container (default: sandbox)")
    p.add_argument("--projects-dir", help="Projects directory on target (default: ~/Desktop/Projects)")
    p.add_argument("--force", action="store_true", help="Force rebuild even if image exists")
    return p.parse_args()


def prompt_if_missing(args):
    """Interactively prompt for any missing required arguments."""
    if not args.host:
        args.host = input(f"{cyan('>>>')} Target host (IP or hostname): ").strip()
    if not args.user:
        args.user = input(f"{cyan('>>>')} SSH username: ").strip()
    if not args.password:
        try:
            pw = getpass.getpass(f"{cyan('>>>')} SSH password (Enter to skip / use keys): ")
            if pw:
                args.password = pw
        except (EOFError, KeyboardInterrupt):
            pass
    if not args.name:
        args.name = input(f"{cyan('>>>')} Sandbox name (e.g. yang, alice): ").strip()
    if not args.projects_dir:
        default = "~/Desktop/Projects"
        val = input(f"{cyan('>>>')} Projects directory on target [{default}]: ").strip()
        args.projects_dir = val if val else default


def main():
    args = parse_args()
    prompt_if_missing(args)

    # Validate
    if not args.host or not args.user or not args.name:
        err("host, user, and name are all required")
        sys.exit(1)

    # Resolve ~ in projects dir (will be expanded on remote)
    if not args.projects_dir:
        args.projects_dir = "~/Desktop/Projects"

    cfg = {
        "host": args.host,
        "user": args.user,
        "password": args.password,
        "name": args.name,
        "ssh_port": args.ssh_port,
        "container_user": args.container_user,
        "projects_dir": args.projects_dir,
        "force": args.force,
    }

    banner(f"Deploying {args.name}-sandbox to {args.user}@{args.host}")

    if not _have_sshpass() and cfg.get("password"):
        warn("sshpass not found — SSH will prompt for password each time")
        warn("Install: brew install sshpass  OR  apt-get install sshpass")

    # Execute steps
    if not step_test_ssh(cfg):
        err("Aborting: cannot connect via SSH")
        sys.exit(1)

    if not step_install_docker(cfg):
        err("Aborting: Docker installation failed")
        sys.exit(1)

    if not step_create_files(cfg):
        err("Aborting: file creation failed")
        sys.exit(1)

    if not step_build_image(cfg, force=args.force):
        err("Aborting: Docker build failed")
        sys.exit(1)

    step_start_and_verify(cfg)
    print_summary(cfg)


if __name__ == "__main__":
    main()
