import socket
import ssl
import threading
import time
import urllib.parse

from backend.app.core.config import (
    get_redis_url,
    get_revocation_backend,
    is_production,
)


class SharedStoreUnavailableError(RuntimeError):
    """Raised when the configured shared Redis store is required but unreachable."""


class _MinimalRedisClient:
    """Minimal RESP2 TCP client using the Python standard library.

    Supports Redis (`redis://` and `rediss://`) without requiring external
    packages at import time, while remaining wire-compatible with redis-py.
    """

    def __init__(self, url: str, socket_timeout: float = 2.0):
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"redis", "rediss"}:
            raise SharedStoreUnavailableError("Unsupported Redis URL scheme.")
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 6379
        self.username = urllib.parse.unquote(parsed.username) if parsed.username else None
        self.password = urllib.parse.unquote(parsed.password) if parsed.password else None
        self.db = int((parsed.path or "/0").lstrip("/") or "0")
        self.use_tls = parsed.scheme == "rediss"
        self.socket_timeout = socket_timeout

    def _open_connection(self):
        sock = socket.create_connection((self.host, self.port), timeout=self.socket_timeout)
        if self.use_tls:
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=self.host)
        return sock

    @staticmethod
    def _encode_command(*parts: object) -> bytes:
        chunks = [f"*{len(parts)}\r\n".encode("ascii")]
        for part in parts:
            raw = part if isinstance(part, bytes) else str(part).encode("utf-8")
            chunks.append(f"${len(raw)}\r\n".encode("ascii"))
            chunks.append(raw)
            chunks.append(b"\r\n")
        return b"".join(chunks)

    @staticmethod
    def _read_line(reader) -> bytes:
        line = reader.readline()
        if not line or not line.endswith(b"\r\n"):
            raise SharedStoreUnavailableError("Unexpected EOF from Redis server.")
        return line[:-2]

    def _read_reply(self, reader):
        prefix = reader.read(1)
        if not prefix:
            raise SharedStoreUnavailableError("Empty response from Redis server.")
        if prefix == b"+":
            return self._read_line(reader).decode("utf-8", errors="replace")
        if prefix == b"-":
            msg = self._read_line(reader).decode("utf-8", errors="replace")
            raise SharedStoreUnavailableError(f"Redis error: {msg}")
        if prefix == b":":
            return int(self._read_line(reader))
        if prefix == b"$":
            length = int(self._read_line(reader))
            if length == -1:
                return None
            data = reader.read(length)
            if len(data) != length or reader.read(2) != b"\r\n":
                raise SharedStoreUnavailableError("Truncated bulk reply from Redis server.")
            return data.decode("utf-8", errors="replace")
        if prefix == b"*":
            count = int(self._read_line(reader))
            if count == -1:
                return None
            return [self._read_reply(reader) for _ in range(count)]
        raise SharedStoreUnavailableError("Invalid RESP reply prefix from Redis server.")

    def execute(self, *parts: object):
        try:
            with self._open_connection() as sock:
                sock.settimeout(self.socket_timeout)
                reader = sock.makefile("rb")
                if self.password is not None:
                    auth_cmd = (
                        ("AUTH", self.username, self.password)
                        if self.username
                        else ("AUTH", self.password)
                    )
                    sock.sendall(self._encode_command(*auth_cmd))
                    self._read_reply(reader)
                if self.db:
                    sock.sendall(self._encode_command("SELECT", self.db))
                    self._read_reply(reader)
                sock.sendall(self._encode_command(*parts))
                return self._read_reply(reader)
        except SharedStoreUnavailableError:
            raise
        except OSError as error:
            raise SharedStoreUnavailableError("Redis store is unavailable.") from error

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.execute("SET", key, value, "EX", max(1, int(ttl_seconds)))

    def set_nx(self, key: str, ttl_seconds: int, value: str) -> bool:
        reply = self.execute(
            "SET", key, value, "NX", "EX", max(1, int(ttl_seconds))
        )
        return reply == "OK"

    def get(self, key: str) -> str | None:
        return self.execute("GET", key)

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> tuple[int, int]:
        count = int(self.execute("INCR", key))
        if count == 1:
            self.execute("EXPIRE", key, max(1, int(ttl_seconds)))
            ttl = max(1, int(ttl_seconds))
        else:
            raw_ttl = int(self.execute("TTL", key))
            if raw_ttl < 0:
                self.execute("EXPIRE", key, max(1, int(ttl_seconds)))
                ttl = max(1, int(ttl_seconds))
            else:
                ttl = max(1, raw_ttl)
        return count, ttl

    def ping(self) -> bool:
        return self.execute("PING") == "PONG"


class _MemoryStore:
    """Thread-safe in-memory store for single-process development/testing."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kv: dict[str, tuple[str, float]] = {}
        self._counters: dict[str, tuple[int, float]] = {}

    def _prune_locked(self, now: float) -> None:
        for key in [k for k, (_, exp) in self._kv.items() if exp <= now]:
            self._kv.pop(key, None)
        for key in [k for k, (_, exp) in self._counters.items() if exp <= now]:
            self._counters.pop(key, None)

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            self._counters.pop(key, None)
            self._kv[key] = (str(value), now + max(1, int(ttl_seconds)))

    def set_nx(self, key: str, ttl_seconds: int, value: str) -> bool:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            if key in self._kv or key in self._counters:
                return False
            self._kv[key] = (str(value), now + max(1, int(ttl_seconds)))
            return True

    def get(self, key: str) -> str | None:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            entry = self._kv.get(key)
            if entry is not None:
                return entry[0]
            counter = self._counters.get(key)
            return str(counter[0]) if counter is not None else None

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> tuple[int, int]:
        now = time.time()
        window = max(1, int(ttl_seconds))
        with self._lock:
            self._prune_locked(now)
            # Mirror Redis: a counter and a plain value share one key space.
            self._kv.pop(key, None)
            current = self._counters.get(key)
            if current is None:
                self._counters[key] = (1, now + window)
                return 1, window
            count, expires_at = current
            new_count = count + 1
            self._counters[key] = (new_count, expires_at)
            remaining = max(1, int(expires_at - now) + 1)
            return new_count, remaining

    def clear(self) -> None:
        with self._lock:
            self._kv.clear()
            self._counters.clear()


_MEMORY_STORE = _MemoryStore()


def _wrap_redis_py(redis_url: str):
    import redis

    client = redis.Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_timeout=2.0,
        socket_connect_timeout=2.0,
        # RESP2 keeps compatibility with older self-hosted Redis servers and with
        # the minimal in-process test server; it avoids the RESP3 HELLO handshake.
        protocol=2,
    )

    class _RedisPyAdapter:
        def setex(self, key: str, ttl_seconds: int, value: str) -> None:
            try:
                client.setex(key, max(1, int(ttl_seconds)), value)
            except Exception as error:
                raise SharedStoreUnavailableError("Redis store is unavailable.") from error

        def set_nx(self, key: str, ttl_seconds: int, value: str) -> bool:
            try:
                return bool(
                    client.set(
                        key,
                        value,
                        nx=True,
                        ex=max(1, int(ttl_seconds)),
                    )
                )
            except Exception as error:
                raise SharedStoreUnavailableError("Redis store is unavailable.") from error

        def get(self, key: str) -> str | None:
            try:
                return client.get(key)
            except Exception as error:
                raise SharedStoreUnavailableError("Redis store is unavailable.") from error

        def incr_with_ttl(self, key: str, ttl_seconds: int) -> tuple[int, int]:
            try:
                # Use the INCR command explicitly: redis-py 8 maps incr() to
                # INCRBY, which minimal Redis-compatible servers may not
                # implement, while semantics here are identical.
                pipe = client.pipeline(transaction=False)
                pipe.execute_command("INCR", key)
                pipe.ttl(key)
                count, ttl = pipe.execute()
                if int(count) == 1 or int(ttl) < 0:
                    client.expire(key, max(1, int(ttl_seconds)))
                    ttl = max(1, int(ttl_seconds))
                return int(count), max(1, int(ttl))
            except Exception as error:
                raise SharedStoreUnavailableError("Redis store is unavailable.") from error

    return _RedisPyAdapter()


def get_shared_store():
    """Return the active revocation/rate-limit store.

    Production fails closed if PROOFCHAIN_REDIS_URL is missing or unreachable.
    Development defaults to an in-memory store unless Redis is explicitly
    configured.
    """
    backend = get_revocation_backend()
    redis_url = get_redis_url()

    if backend == "memory" and not is_production():
        return _MEMORY_STORE

    if is_production() or backend == "redis" or redis_url:
        if not redis_url:
            raise SharedStoreUnavailableError(
                "PROOFCHAIN_REDIS_URL must be configured for shared token revocation."
            )
        try:
            return _wrap_redis_py(redis_url)
        except ImportError:
            return _MinimalRedisClient(redis_url)

    return _MEMORY_STORE


def clear_memory_store() -> None:
    """Clear in-memory fallback store (for isolated test runs)."""
    _MEMORY_STORE.clear()
