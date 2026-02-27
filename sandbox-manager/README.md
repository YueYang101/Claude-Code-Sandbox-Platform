# Claude Sandbox Manager

A FastAPI + Vue 3 web application for managing Docker sandbox containers across local and remote hosts.

## Prerequisites

- Python 3.10+
- Node.js 18+
- Docker (optional, for local sandbox management)
- `bc` (usually pre-installed)

### Linux (Ubuntu/Debian)

```bash
apt-get update && apt-get install -y python3 python3-pip nodejs npm docker.io bc
```

### macOS

```bash
brew install python node
# Install Docker Desktop from https://docker.com
```

## Quick Start

```bash
cd sandbox-manager
./dev.sh
```

This will:
1. Detect your OS (macOS or Linux) and collect host stats
2. Install backend Python dependencies
3. Install frontend Node dependencies
4. Start the FastAPI backend on port 8080
5. Start the Vite dev server on port 5173

Open http://localhost:5173 in your browser.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `HOST_PROJECTS_DIR` | `~/projects` | Host directory where projects live |
| `HOST_INFO_PATH` | `data/.host-info.json` | Path to host stats JSON file |
| `DB_PATH` | `data/sandbox-manager.db` | SQLite database path |
| `COMPOSE_FILE` | `../docker-compose.yml` | Docker Compose file path |
| `KNOWN_REMOTES` | `[]` | JSON array of remote hosts to seed on startup |

## Production Build

```bash
# Build frontend
cd frontend && npm run build
# Output goes to backend/static/

# Run backend (serves frontend from static/)
cd backend
uvicorn app:create_app --factory --host 0.0.0.0 --port 8080
```

## Architecture

- **Backend**: FastAPI with SQLite (aiosqlite), SSH connection pooling, WebSocket monitoring
- **Frontend**: Vue 3 + TypeScript, Pinia stores, Naive UI components
- **Real-time**: WebSocket streams for system stats, container monitoring, terminal access, build logs
