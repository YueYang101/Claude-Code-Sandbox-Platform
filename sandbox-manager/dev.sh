#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$(dirname "$SCRIPT_DIR")/docker-compose.yml}"
DOCKER_AVAILABLE=false

# --- Ensure data directory exists ---
mkdir -p "$SCRIPT_DIR/data"

# --- Check if Docker is available ---
if docker info >/dev/null 2>&1; then
  DOCKER_AVAILABLE=true
else
  echo "==> Docker not running."
  echo "    Install/start Docker Desktop to manage local sandboxes."
  echo "    Continuing without Docker (remote-only mode)..."
  echo ""
fi

# --- Cross-platform port killing helper ---
kill_port() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -ti:"$1" | xargs kill -9 2>/dev/null || true
  else
    fuser -k "$1/tcp" 2>/dev/null || true
  fi
}

# --- Generate host info for the backend ---
echo "==> Writing host info..."
HOST_INFO_FILE="${HOST_INFO_PATH:-$SCRIPT_DIR/data/.host-info.json}"

write_host_info() {
  OS_TYPE="$(uname -s)"

  if [ "$OS_TYPE" = "Darwin" ]; then
    # --- macOS ---
    RAM_BYTES=$(sysctl -n hw.memsize 2>/dev/null || echo 0)
    RAM_GB=$(echo "scale=1; $RAM_BYTES / 1073741824" | bc 2>/dev/null || echo 0)
    RAM_MB=$(echo "$RAM_BYTES / 1048576" | bc 2>/dev/null || echo 0)
    CPUS=$(sysctl -n hw.ncpu 2>/dev/null || echo 0)
    OS_NAME="$(sw_vers -productName 2>/dev/null || echo macOS) $(sw_vers -productVersion 2>/dev/null || echo '')"
    ARCH=$(uname -m 2>/dev/null || echo "unknown")

    # Disk (live)
    DISK_INFO=$(df -g / 2>/dev/null | tail -1 | awk '{print $2, $3, $4}')
    DISK_TOTAL=$(echo "$DISK_INFO" | awk '{print $1}')
    DISK_USED=$(echo "$DISK_INFO" | awk '{print $2}')
    DISK_FREE=$(echo "$DISK_INFO" | awk '{print $3}')

    # Memory used (macOS vm_stat: active + wired + compressed pages)
    PAGE_SIZE=$(sysctl -n hw.pagesize 2>/dev/null || echo 16384)
    PAGES_ACTIVE=$(vm_stat 2>/dev/null | awk '/Pages active/ {gsub(/\./,"",$3); print $3}')
    PAGES_WIRED=$(vm_stat 2>/dev/null | awk '/Pages wired/ {gsub(/\./,"",$4); print $4}')
    PAGES_COMPRESSED=$(vm_stat 2>/dev/null | awk '/Pages occupied by compressor/ {gsub(/\./,"",$5); print $5}')
    MEM_USED_MB=$(( (${PAGES_ACTIVE:-0} + ${PAGES_WIRED:-0} + ${PAGES_COMPRESSED:-0}) * PAGE_SIZE / 1048576 ))
    MEM_PERCENT=$(echo "scale=1; $MEM_USED_MB * 100 / $RAM_MB" | bc 2>/dev/null || echo 0)

    # CPU usage (macOS top, idle%)
    CPU_LINE=$(top -l 2 -n 0 -s 0 2>/dev/null | grep "CPU usage" | tail -1)
    CPU_IDLE=$(echo "$CPU_LINE" | grep -oE '[0-9.]+% idle' | grep -oE '[0-9.]+')
    CPU_PERCENT=$(echo "scale=1; 100 - ${CPU_IDLE:-100}" | bc 2>/dev/null || echo 0)
  else
    # --- Linux ---
    RAM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
    RAM_GB=$(echo "scale=1; $RAM_KB / 1048576" | bc 2>/dev/null || echo 0)
    RAM_MB=$(echo "$RAM_KB / 1024" | bc 2>/dev/null || echo 0)
    CPUS=$(nproc 2>/dev/null || echo 0)
    OS_NAME=$(grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d'"' -f2 || echo "Linux")
    ARCH=$(uname -m 2>/dev/null || echo "unknown")

    # Disk
    DISK_LINE=$(df -BG / 2>/dev/null | tail -1)
    DISK_TOTAL=$(echo "$DISK_LINE" | awk '{gsub(/G/,"",$2); print $2}')
    DISK_USED=$(echo "$DISK_LINE" | awk '{gsub(/G/,"",$3); print $3}')
    DISK_FREE=$(echo "$DISK_LINE" | awk '{gsub(/G/,"",$4); print $4}')

    # Memory used
    MEM_INFO=$(free -m 2>/dev/null | awk '/Mem:/ {print $3, $2}')
    MEM_USED_MB=$(echo "$MEM_INFO" | awk '{print $1}')
    MEM_TOTAL_MB=$(echo "$MEM_INFO" | awk '{print $2}')
    MEM_PERCENT=$(echo "scale=1; ${MEM_USED_MB:-0} * 100 / ${MEM_TOTAL_MB:-1}" | bc 2>/dev/null || echo 0)

    # CPU usage (idle% from top)
    CPU_IDLE=$(top -bn1 2>/dev/null | awk '/%Cpu/ {for(i=1;i<=NF;i++) if($i=="id," || $i=="id") print $(i-1)}')
    CPU_PERCENT=$(echo "scale=1; 100 - ${CPU_IDLE:-100}" | bc 2>/dev/null || echo 0)
  fi

  # Uptime (cross-platform)
  UPTIME_STR=$(uptime | sed 's/.*up /up /' | sed 's/,.*//')

  # GPU info (nvidia-smi)
  GPU_NAME=""
  GPU_UTIL=0
  GPU_MEM_USED=0
  GPU_MEM_TOTAL=0
  GPU_TEMP=0
  GPU_CSV=$(nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits 2>/dev/null || echo "")
  if [ -n "$GPU_CSV" ]; then
    GPU_NAME=$(echo "$GPU_CSV" | head -1 | cut -d',' -f1 | xargs)
    GPU_UTIL=$(echo "$GPU_CSV" | head -1 | cut -d',' -f2 | xargs)
    GPU_MEM_USED=$(echo "$GPU_CSV" | head -1 | cut -d',' -f3 | xargs)
    GPU_MEM_TOTAL=$(echo "$GPU_CSV" | head -1 | cut -d',' -f4 | xargs)
    GPU_TEMP=$(echo "$GPU_CSV" | head -1 | cut -d',' -f5 | xargs)
  fi

  cat > "$HOST_INFO_FILE" <<HOSTEOF
{"ram_gb":${RAM_GB},"cpus":${CPUS},"os":"${OS_NAME}","disk_total_gb":${DISK_TOTAL:-0},"disk_free_gb":${DISK_FREE:-0},"disk_used_gb":${DISK_USED:-0},"arch":"${ARCH}","mem_used_mb":${MEM_USED_MB:-0},"mem_percent":${MEM_PERCENT:-0},"cpu_percent":${CPU_PERCENT:-0},"uptime":"${UPTIME_STR}","gpu_name":"${GPU_NAME}","gpu_utilization":${GPU_UTIL:-0},"gpu_memory_used_mb":${GPU_MEM_USED:-0},"gpu_memory_total_mb":${GPU_MEM_TOTAL:-0},"gpu_temp_c":${GPU_TEMP:-0}}
HOSTEOF
}

# Write once immediately
write_host_info
echo "    Host: ${OS_NAME}, ${RAM_GB} GB RAM, ${CPUS} CPUs"

# Background updater (killed by cleanup trap)
( while true; do sleep 5; write_host_info; done ) &
HOST_INFO_PID=$!

# --- Kill any leftover dev servers ---
kill_port 8080
kill_port 5173
sleep 1

# --- Install backend deps ---
echo "==> Installing backend dependencies..."
pip install -q -r "$SCRIPT_DIR/backend/requirements.txt"

# --- Install frontend deps ---
echo "==> Installing frontend dependencies..."
cd "$SCRIPT_DIR/frontend" && npm install --silent
cd "$SCRIPT_DIR"

# --- Start backend in background ---
echo "==> Starting backend on :8080..."
export DB_PATH="$SCRIPT_DIR/data/sandbox-manager.db"
export HOST_INFO_PATH="$HOST_INFO_FILE"
cd "$SCRIPT_DIR/backend"
nohup uvicorn app:create_app --factory --host 0.0.0.0 --port 8080 --reload > /tmp/backend.log 2>&1 &
BACKEND_PID=$!
cd "$SCRIPT_DIR"
sleep 2

# --- Verify backend started ---
if curl -sf http://localhost:8080/api/v1/system/settings >/dev/null 2>&1; then
  echo "    Backend OK"
else
  echo "    WARNING: Backend may not have started. Check /tmp/backend.log"
fi

# --- Start frontend (stays attached so Ctrl+C stops it) ---
echo "==> Starting frontend on :5173..."
echo ""
echo "  Open http://localhost:5173"
echo ""

cleanup() {
  echo ""
  echo "Shutting down..."
  kill $HOST_INFO_PID 2>/dev/null || true
  kill $BACKEND_PID 2>/dev/null || true
  kill_port 8080
  kill_port 5173
  exit 0
}
trap cleanup SIGINT SIGTERM

cd "$SCRIPT_DIR/frontend" && npx vite --host 0.0.0.0
