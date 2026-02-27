#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

COMPOSE="docker compose"
SERVICE="claude-sandbox"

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
    echo "Claude Code Docker Sandbox"
    echo "=========================="
    echo ""
    echo "  1) claude  — Launch Claude Code (--dangerously-skip-permissions)"
    echo "  2) bash    — Open a bash shell in the container"
    echo "  3) stop    — Stop the sandbox container"
    echo "  4) rebuild — Rebuild image from scratch (no cache)"
    echo "  5) status  — Show container status"
    echo "  6) exit    — Quit this menu"
    echo ""
    echo "  SSH access: ssh root@localhost -p 2222  (password: sandbox)"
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
