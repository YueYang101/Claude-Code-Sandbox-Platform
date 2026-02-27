"""SSH connection pool and command execution via Paramiko."""

import asyncio
import logging
from typing import Optional
import paramiko

logger = logging.getLogger(__name__)


class SSHConnection:
    """Manages a single SSH connection to a remote host."""

    def __init__(self, host: str, user: str, password: str = "", port: int = 22):
        self.host = host
        self.user = user
        self.password = password
        self.port = port
        self._client: Optional[paramiko.SSHClient] = None

    def connect(self):
        if self._client is not None:
            try:
                self._client.exec_command("echo ok", timeout=5)
                return
            except Exception:
                self.close()

        self._client = paramiko.SSHClient()
        self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        connect_kwargs = {
            "hostname": self.host,
            "port": self.port,
            "username": self.user,
            "timeout": 10,
            "allow_agent": True,
            "look_for_keys": True,
        }
        if self.password:
            connect_kwargs["password"] = self.password
        self._client.connect(**connect_kwargs)

    def exec_command(self, command: str, timeout: int = 30) -> tuple[int, str, str]:
        """Execute a command and return (exit_code, stdout, stderr)."""
        self.connect()
        _, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        exit_code = stdout.channel.recv_exit_status()
        return exit_code, stdout.read().decode("utf-8", errors="replace"), stderr.read().decode("utf-8", errors="replace")

    def open_shell(self) -> paramiko.Channel:
        """Open an interactive shell channel for terminal use."""
        self.connect()
        channel = self._client.invoke_shell(term="xterm-256color", width=120, height=40)
        return channel

    def close(self):
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    @property
    def is_connected(self) -> bool:
        if self._client is None:
            return False
        transport = self._client.get_transport()
        return transport is not None and transport.is_active()


class SSHPool:
    """Pool of SSH connections keyed by string key (e.g. 'remote:3', 'sandbox:7')."""

    def __init__(self):
        self._connections: dict[str, SSHConnection] = {}

    def get_or_create(self, key: str, host: str, user: str, password: str = "", port: int = 22) -> SSHConnection:
        conn = self._connections.get(key)
        if conn and conn.is_connected:
            return conn
        conn = SSHConnection(host, user, password, port=port)
        self._connections[key] = conn
        return conn

    def remove(self, key: str):
        conn = self._connections.pop(key, None)
        if conn:
            conn.close()

    def close_all(self):
        for conn in self._connections.values():
            conn.close()
        self._connections.clear()


# Global pool instance
ssh_pool = SSHPool()


async def run_ssh_command(remote_id: int, host: str, user: str, password: str,
                          command: str, timeout: int = 30,
                          port: int = 22, pool_key: str | None = None) -> tuple[int, str, str]:
    """Run an SSH command asynchronously using the pool."""
    loop = asyncio.get_event_loop()
    key = pool_key if pool_key is not None else f"remote:{remote_id}"

    def _run():
        conn = ssh_pool.get_or_create(key, host, user, password, port=port)
        return conn.exec_command(command, timeout=timeout)

    return await loop.run_in_executor(None, _run)


async def test_ssh_connection(host: str, user: str, password: str) -> tuple[bool, str]:
    """Test if SSH connection works. Returns (success, message)."""
    loop = asyncio.get_event_loop()

    def _test():
        conn = SSHConnection(host, user, password)
        try:
            conn.connect()
            code, out, _ = conn.exec_command("echo OK")
            if code == 0 and "OK" in out:
                return True, "Connection successful"
            return False, f"Unexpected response: {out}"
        except paramiko.AuthenticationException:
            return False, "Authentication failed"
        except paramiko.SSHException as e:
            return False, f"SSH error: {e}"
        except Exception as e:
            return False, f"Connection failed: {e}"
        finally:
            conn.close()

    return await loop.run_in_executor(None, _test)
