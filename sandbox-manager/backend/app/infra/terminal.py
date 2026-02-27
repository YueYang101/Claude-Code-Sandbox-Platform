"""WebSocket terminal bridge: xterm.js <-> WebSocket <-> Paramiko SSH / Docker exec."""

import asyncio
import fcntl
import json
import logging
import os
import pty
import struct
import termios
from fastapi import WebSocket, WebSocketDisconnect
from .ssh_manager import SSHConnection

logger = logging.getLogger(__name__)


async def terminal_session(
    websocket: WebSocket,
    host: str,
    user: str,
    password: str,
    sandbox_name: str,
    projects_dir: str,
):
    """Bridge a WebSocket connection to an SSH shell inside a Docker container (remote)."""
    await websocket.accept()

    loop = asyncio.get_event_loop()
    conn = SSHConnection(host, user, password)

    try:
        await loop.run_in_executor(None, conn.connect)
        channel = await loop.run_in_executor(None, conn.open_shell)
        channel.settimeout(0.1)

        service = f"{sandbox_name}-sandbox"
        sandbox_dir = f"{projects_dir}/{sandbox_name}-sandbox"
        enter_cmd = (
            f"if [ -d '{sandbox_dir}' ]; then "
            f"cd {sandbox_dir} && docker compose exec {service} bash -l; "
            f"else "
            f"docker exec -it {service} bash -l 2>/dev/null || docker exec -it {sandbox_name} bash -l; "
            f"fi\n"
        )
        channel.send(enter_cmd.encode())

        async def read_from_ssh():
            while True:
                try:
                    data = await loop.run_in_executor(None, lambda: channel.recv(4096))
                    if not data:
                        break
                    await websocket.send_bytes(data)
                except TimeoutError:
                    await asyncio.sleep(0.05)
                except Exception as e:
                    logger.debug(f"SSH read error: {e}")
                    break

        async def write_to_ssh():
            while True:
                try:
                    data = await websocket.receive()
                    if "bytes" in data and data["bytes"]:
                        channel.send(data["bytes"])
                    elif "text" in data and data["text"]:
                        text = data["text"]
                        if text.startswith('{"type":"resize"'):
                            msg = json.loads(text)
                            cols = msg.get("cols", 120)
                            rows = msg.get("rows", 40)
                            channel.resize_pty(width=cols, height=rows)
                        else:
                            channel.send(text.encode())
                except WebSocketDisconnect:
                    break
                except Exception as e:
                    logger.debug(f"WebSocket read error: {e}")
                    break

        read_task = asyncio.create_task(read_from_ssh())
        write_task = asyncio.create_task(write_to_ssh())
        done, pending = await asyncio.wait(
            [read_task, write_task], return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()

    except Exception as e:
        logger.error(f"Terminal session error: {e}")
        try:
            await websocket.send_text(f"\r\nConnection error: {e}\r\n")
        except Exception:
            pass
    finally:
        conn.close()
        try:
            await websocket.close()
        except Exception:
            pass


async def terminal_session_direct(
    websocket: WebSocket,
    container_name: str,
    ssh_port: int = 2222,
):
    """Bridge a WebSocket connection to a local Docker container using docker exec with a real PTY."""
    await websocket.accept()

    master_fd, slave_fd = pty.openpty()
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker", "exec", "-it", container_name, "bash", "-l",
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
        )
        os.close(slave_fd)
        slave_fd = -1

        loop = asyncio.get_event_loop()

        async def read_from_pty():
            while True:
                try:
                    data = await loop.run_in_executor(None, lambda: os.read(master_fd, 4096))
                    if not data:
                        break
                    await websocket.send_bytes(data)
                except OSError:
                    break
                except Exception as e:
                    logger.debug(f"PTY read error: {e}")
                    break

        async def write_to_pty():
            while True:
                try:
                    data = await websocket.receive()
                    if "bytes" in data and data["bytes"]:
                        os.write(master_fd, data["bytes"])
                    elif "text" in data and data["text"]:
                        text = data["text"]
                        if text.startswith('{"type":"resize"'):
                            msg = json.loads(text)
                            rows = msg.get("rows", 40)
                            cols = msg.get("cols", 120)
                            winsize = struct.pack("HHHH", rows, cols, 0, 0)
                            fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)
                        else:
                            os.write(master_fd, text.encode())
                except WebSocketDisconnect:
                    break
                except OSError:
                    break
                except Exception as e:
                    logger.debug(f"WebSocket write error: {e}")
                    break

        read_task = asyncio.create_task(read_from_pty())
        write_task = asyncio.create_task(write_to_pty())
        done, pending = await asyncio.wait(
            [read_task, write_task], return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()

    except Exception as e:
        logger.error(f"Direct terminal error: {e}")
        try:
            await websocket.send_text(f"\r\nConnection error: {e}\r\n")
        except Exception:
            pass
    finally:
        try:
            os.close(master_fd)
        except OSError:
            pass
        if slave_fd != -1:
            try:
                os.close(slave_fd)
            except OSError:
                pass
        if proc:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            await websocket.close()
        except Exception:
            pass
