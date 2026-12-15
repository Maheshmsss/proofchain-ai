from datetime import date
import io
import socketserver
import threading
import time
import zipfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_db
from backend.app.api.routes import documents as documents_route
from backend.app.auth.redis_store import SharedStoreUnavailableError, clear_memory_store
from backend.app.auth.security import (
    RevokedTokenError,
    create_token,
    decode_token,
    revoke_token,
    revoke_user_tokens,
)
from backend.app.database.session import Base as ModelBase, build_sqlserver_connection_string
from backend.main import create_app


class _InProcessRespRedis:
    """Minimal RESP2 TCP server for multi-worker & restart revocation/rate-limit tests."""

    def __init__(self):
        self.lock = threading.Lock()
        self.data: dict[str, tuple[str, float]] = {}

        parent = self

        class Handler(socketserver.StreamRequestHandler):
            def _read_command(self):
                header = self.rfile.readline()
                if not header:
                    return None
                if not header.startswith(b"*"):
                    return header.decode("utf-8").strip().split()
                argc = int(header[1:].strip())
                args = []
                for _ in range(argc):
                    len_line = self.rfile.readline()
                    length = int(len_line[1:].strip())
                    arg = self.rfile.read(length)
                    self.rfile.read(2)  # CRLF
                    args.append(arg.decode("utf-8"))
                return args

            def _send_bulk(self, value: str | None):
                if value is None:
                    self.wfile.write(b"$-1\r\n")
                else:
                    raw = value.encode("utf-8")
                    self.wfile.write(f"${len(raw)}\r\n".encode("ascii") + raw + b"\r\n")

            def handle(self):
                while True:
                    args = self._read_command()
                    if not args:
                        break
                    cmd = args[0].upper()
                    now = time.time()
                    with parent.lock:
                        expired = [k for k, (_, exp) in parent.data.items() if exp <= now]
                        for k in expired:
                            parent.data.pop(k, None)

                        if cmd == "PING":
                            self.wfile.write(b"+PONG\r\n")
                        elif cmd == "SELECT":
                            self.wfile.write(b"+OK\r\n")
                        elif cmd == "CLIENT":
                            # redis-py sends CLIENT SETINFO during connection setup.
                            self.wfile.write(b"+OK\r\n")
                        elif cmd == "SET" and len(args) >= 3:
                            flags = [arg.upper() for arg in args[3:]]
                            if "NX" in flags and args[1] in parent.data:
                                self.wfile.write(b"$-1\r\n")
                            else:
                                ttl = 60
                                if "EX" in flags:
                                    ttl = int(args[flags.index("EX") + 1])
                                parent.data[args[1]] = (args[2], now + ttl)
                                self.wfile.write(b"+OK\r\n")
                        elif cmd == "SETEX" and len(args) >= 4:
                            parent.data[args[1]] = (args[3], now + int(args[2]))
                            self.wfile.write(b"+OK\r\n")
                        elif cmd == "GET" and len(args) >= 2:
                            entry = parent.data.get(args[1])
                            self._send_bulk(entry[0] if entry else None)
                        elif cmd == "INCR" and len(args) >= 2:
                            entry = parent.data.get(args[1])
                            if entry:
                                new_val = int(entry[0]) + 1
                                parent.data[args[1]] = (str(new_val), entry[1])
                            else:
                                new_val = 1
                                parent.data[args[1]] = ("1", now + 60)
                            self.wfile.write(f":{new_val}\r\n".encode("ascii"))
                        elif cmd == "EXPIRE" and len(args) >= 3:
                            entry = parent.data.get(args[1])
                            if entry:
                                parent.data[args[1]] = (entry[0], now + int(args[2]))
                                self.wfile.write(b":1\r\n")
                            else:
                                self.wfile.write(b":0\r\n")
                        elif cmd == "TTL" and len(args) >= 2:
                            entry = parent.data.get(args[1])
                            if not entry:
                                self.wfile.write(b":-2\r\n")
                            else:
                                self.wfile.write(
                                    f":{max(1, int(entry[1] - now))}\r\n".encode("ascii")
                                )
                        else:
                            self.wfile.write(b"-ERR unsupported command\r\n")
                    self.wfile.flush()

        class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
            allow_reuse_address = True
            # redis-py keeps connections alive; joining handler threads in
            # server_close() deadlocks the suite. Daemon handlers let the
            # server shut down without waiting for idle keep-alive sockets.
            daemon_threads = True
            block_on_close = False

        self.server = ThreadedServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


def _make_isolated_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ModelBase.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    app = create_app()

    def override_get_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return app, engine


def test_redis_shared_revocation_across_workers_and_restart(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "StrongProdKey#9xK2mP7qR4vW8zB5nL1c")
    with _InProcessRespRedis() as redis_srv:
        monkeypatch.setenv("PROOFCHAIN_REDIS_URL", f"redis://127.0.0.1:{redis_srv.port}/0")
        monkeypatch.setenv("PROOFCHAIN_REVOCATION_BACKEND", "redis")

        app1, engine = _make_isolated_client()
        try:
            with TestClient(app1) as worker1:
                reg = worker1.post(
                    "/auth/register",
                    json={
                        "organization_name": "Shared Redis Org",
                        "email": "redis-owner@example.com",
                        "full_name": "Redis Owner",
                        "password": "strong-password-123",
                    },
                )
                assert reg.status_code == 201
                tokens = reg.json()
                access_token = tokens["access_token"]
                refresh_token = tokens["refresh_token"]

                # Worker 1 rotates refresh token; Worker 2 (after restart/new app) rejects reused token
                rotated = worker1.post("/auth/refresh", json={"refresh_token": refresh_token})
                assert rotated.status_code == 200
                fresh_access = rotated.json()["access_token"]
                fresh_refresh = rotated.json()["refresh_token"]

            clear_memory_store()  # Simulate process restart losing in-memory dicts

            app2 = create_app()
            app2.dependency_overrides = app1.dependency_overrides
            with TestClient(app2) as worker2:
                # Reusing old rotated refresh token fails AND invalidates all user sessions
                reuse = worker2.post("/auth/refresh", json={"refresh_token": refresh_token})
                assert reuse.status_code == 401
                assert (
                    worker2.get("/auth/me", headers={"Authorization": f"Bearer {fresh_access}"}).status_code
                    == 401
                )
                assert (
                    worker2.post("/auth/refresh", json={"refresh_token": fresh_refresh}).status_code
                    == 401
                )

                # Fresh login works and logout revokes across workers
                login = worker2.post(
                    "/auth/login",
                    json={"email": "redis-owner@example.com", "password": "strong-password-123"},
                )
                assert login.status_code == 200
                new_access = login.json()["access_token"]
                assert (
                    worker2.post(
                        "/auth/logout",
                        headers={"Authorization": f"Bearer {new_access}"},
                    ).status_code
                    == 200
                )
                assert (
                    worker2.get("/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code
                    == 401
                )
                assert (
                    worker2.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"}).status_code
                    == 401
                )
        finally:
            ModelBase.metadata.drop_all(bind=engine)
            engine.dispose()


def test_redis_unavailable_fails_closed(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "StrongProdKey#9xK2mP7qR4vW8zB5nL1c")
    token = create_token(
        user_id=1, organization_id=1, role="owner", token_type="access", minutes=10
    )
    # Point to a closed port -> must fail closed, never silently accept
    monkeypatch.setenv("PROOFCHAIN_REDIS_URL", "redis://127.0.0.1:1/0")
    monkeypatch.setenv("PROOFCHAIN_REVOCATION_BACKEND", "redis")
    with pytest.raises(SharedStoreUnavailableError):
        decode_token(token)

    # Production without PROOFCHAIN_REDIS_URL also fails closed
    monkeypatch.setenv("PROOFCHAIN_ENV", "production")
    monkeypatch.setenv("PROOFCHAIN_REDIS_URL", "")
    monkeypatch.setenv("PROOFCHAIN_REVOCATION_BACKEND", "auto")
    with pytest.raises(SharedStoreUnavailableError):
        revoke_token("some-jti", time.time() + 60)


def test_user_level_revocation_invalidates_prior_tokens(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    clear_memory_store()
    old_token = create_token(
        user_id=42, organization_id=1, role="owner", token_type="access", minutes=15
    )
    revoke_user_tokens(42, revoked_before=time.time() + 1)
    with pytest.raises(RevokedTokenError):
        decode_token(old_token)


def test_jwt_secret_validation_and_rotation(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "replace-with-at-least-32-random-characters")
    with pytest.raises(RuntimeError):
        create_token(user_id=1, organization_id=1, role="owner", token_type="access", minutes=5)

    monkeypatch.setenv("PROOFCHAIN_ENV", "production")
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    with pytest.raises(RuntimeError):
        create_token(user_id=1, organization_id=1, role="owner", token_type="access", minutes=5)

    # Rotation: sign with old secret, verify with new primary + previous secret
    monkeypatch.setenv("PROOFCHAIN_ENV", "development")
    old_secret = "OldProdSecret!A1b2C3d4E5f6G7h8I9j0"
    new_secret = "NewProdSecret@Z9y8X7w6V5u4T3s2R1q0"
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", old_secret)
    old_token = create_token(
        user_id=7, organization_id=3, role="admin", token_type="access", minutes=5
    )
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", new_secret)
    monkeypatch.setenv("PROOFCHAIN_JWT_PREVIOUS_SECRETS", old_secret)
    claims = decode_token(old_token, check_revocation=False)
    assert claims["sub"] == "7"


def test_sqlserver_connection_tls_policy(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_ENV", "production")
    monkeypatch.delenv("PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE", raising=False)
    monkeypatch.setenv("PROOFCHAIN_DB_HOST_NAME_IN_CERT", "sql.internal.example")
    conn_str = build_sqlserver_connection_string()
    assert "Encrypt=yes;" in conn_str
    assert "TrustServerCertificate=no;" in conn_str
    assert "HostNameInCertificate=sql.internal.example;" in conn_str

    monkeypatch.setenv("PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE", "yes")
    with pytest.raises(RuntimeError):
        build_sqlserver_connection_string()


def test_auth_rate_limiting_across_workers(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "StrongProdKey#9xK2mP7qR4vW8zB5nL1c")
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_LOGIN", "3")
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_REGISTER", "2")
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")

    with _InProcessRespRedis() as redis_srv:
        monkeypatch.setenv("PROOFCHAIN_REDIS_URL", f"redis://127.0.0.1:{redis_srv.port}/0")
        monkeypatch.setenv("PROOFCHAIN_REVOCATION_BACKEND", "redis")
        app1, engine = _make_isolated_client()
        app2 = create_app()
        app2.dependency_overrides = app1.dependency_overrides
        try:
            with TestClient(app1) as w1, TestClient(app2) as w2:
                # Login rate limit enforced across two workers without revealing account existence
                assert w1.post("/auth/login", json={"email": "nobody@example.com", "password": "bad"}).status_code == 401
                assert w2.post("/auth/login", json={"email": "nobody@example.com", "password": "bad"}).status_code == 401
                assert w1.post("/auth/login", json={"email": "nobody@example.com", "password": "bad"}).status_code == 401
                limited = w2.post("/auth/login", json={"email": "nobody@example.com", "password": "bad"})
                assert limited.status_code == 429
                assert "Retry-After" in limited.headers

                # Register rate limit
                assert w1.post("/auth/register", json={"organization_name": "RL1", "email": "rl1@example.com", "full_name": "RL One", "password": "strong-password-123"}).status_code == 201
                assert w2.post("/auth/register", json={"organization_name": "RL2", "email": "rl2@example.com", "full_name": "RL Two", "password": "strong-password-123"}).status_code == 201
                reg_limited = w1.post("/auth/register", json={"organization_name": "RL3", "email": "rl3@example.com", "full_name": "RL Three", "password": "strong-password-123"})
                assert reg_limited.status_code == 429
        finally:
            ModelBase.metadata.drop_all(bind=engine)
            engine.dispose()


def test_httponly_cookie_refresh_and_logout(client):
    reg = client.post(
        "/auth/register",
        json={
            "organization_name": "Cookie Org",
            "email": "cookie@example.com",
            "full_name": "Cookie Owner",
            "password": "strong-password-123",
        },
    )
    assert reg.status_code == 201
    assert "proofchain_refresh_token" in client.cookies
    access = reg.json()["access_token"]

    # Refresh using HttpOnly cookie alone (no JSON body)
    refreshed = client.post("/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    # Logout using cookie + access header
    logged_out = client.post("/auth/logout", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"})
    assert logged_out.status_code == 200
    assert client.post("/auth/refresh").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {access}"}).status_code == 200
    assert client.post("/auth/logout-all", headers={"Authorization": f"Bearer {access}"}).status_code == 200
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {access}"}).status_code == 401


def test_production_cors_https_and_security_headers(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_ENV", "production")
    monkeypatch.setenv("PROOFCHAIN_ALLOWED_ORIGINS", "*")
    with pytest.raises(RuntimeError):
        create_app()

    monkeypatch.setenv("PROOFCHAIN_ALLOWED_ORIGINS", "https://app.proofchain.example")
    monkeypatch.setenv("PROOFCHAIN_FORCE_HTTPS", "true")
    monkeypatch.setenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "testclient")
    monkeypatch.setenv("PROOFCHAIN_ALLOWED_HOSTS", "api.proofchain.example")
    monkeypatch.setenv("PROOFCHAIN_ENABLE_DOCS", "false")
    prod_app = create_app()
    with TestClient(prod_app, base_url="http://api.proofchain.example") as http_client:
        redirect = http_client.get("/health", follow_redirects=False)
        assert redirect.status_code == 307
        assert redirect.headers["location"].startswith("https://")
        assert "Strict-Transport-Security" in redirect.headers

        # Docs disabled in production
        proxied = http_client.get("/docs", headers={"X-Forwarded-Proto": "https"})
        assert proxied.status_code == 404
        ok = http_client.get("/health", headers={"X-Forwarded-Proto": "https"})
        assert ok.status_code == 200
        assert ok.headers["X-Content-Type-Options"] == "nosniff"
        assert ok.headers["X-Frame-Options"] == "DENY"


def test_document_security_headers_bomb_protection_and_audit_logs(client, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_route, "UPLOAD_DIR", tmp_path)
    customer = client.post("/customers/", json={"company_name": "Doc Hardening Customer"}).json()
    po = client.post(
        "/purchase-orders/",
        json={
            "po_number": "DOC-SEC-PO",
            "customer_id": customer["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "100.00",
        },
    ).json()

    # Zip-bomb XLSX simulation (excessive compression ratio)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", "A" * (2 * 1024 * 1024))
    bomb_res = client.post(
        "/documents/upload",
        data={"document_category": "purchase_order", "purchase_order_id": str(po["id"])},
        files={"file": ("bomb.xlsx", bomb_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bomb_res.status_code == 400

    # Valid PNG stored under tenant-scoped org_<id> directory
    from PIL import Image

    img_buf = io.BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(img_buf, format="PNG")
    valid_png = client.post(
        "/documents/upload",
        data={"document_category": "purchase_order", "purchase_order_id": str(po["id"])},
        files={"file": ("proof.png", img_buf.getvalue(), "image/png")},
    )
    assert valid_png.status_code == 200
    doc = valid_png.json()
    assert f"org_" in doc["file_path"]

    preview = client.get(f"/documents/{doc['id']}/preview")
    assert preview.status_code == 200
    assert preview.headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in preview.headers["Content-Security-Policy"]

    download = client.get(f"/documents/{doc['id']}/download")
    assert download.status_code == 200
    assert download.headers["X-Content-Type-Options"] == "nosniff"

    # CSV upload + extraction audit event + sanitized 500 error
    csv_one = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "purchase_order_id": str(po["id"])},
        files={"file": ("inv.csv", b"invoice_number,total_amount\nINV-1,100\n", "text/csv")},
    ).json()
    extracted = client.post(f"/documents/{csv_one['id']}/extract")
    assert extracted.status_code == 200

    # Relationship creation creates an audit log
    rel = client.post(
        "/evidence-graph/relationships",
        json={
            "source_evidence_id": csv_one["id"],
            "target_evidence_id": doc["id"],
            "relationship_type": "invoice_matches_purchase_order",
        },
    )
    assert rel.status_code == 200

    logs = client.get("/audit-logs/").json()
    assert any(log["entity_type"] == "Evidence" and log["action"] == "EXTRACT" for log in logs)
    assert any(log["entity_type"] == "EvidenceRelationship" and log["action"] == "CREATE" for log in logs)

    # Extraction unexpected failure never leaks raw exception text
    import backend.app.document_processing.document_dispatcher as dispatcher

    monkeypatch.setattr(
        dispatcher,
        "process_document",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("SECRET_INTERNAL_PATH_C:\\secret")),
    )
    err = client.post(f"/documents/{csv_one['id']}/extract")
    assert err.status_code == 500
    assert "SECRET_INTERNAL_PATH" not in err.json()["detail"]

    # Malware scanner enabled but unavailable fails closed with 503
    monkeypatch.setenv("PROOFCHAIN_MALWARE_SCANNER", "clamav")
    monkeypatch.setenv("PROOFCHAIN_CLAMAV_PORT", "1")
    blocked = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "purchase_order_id": str(po["id"])},
        files={"file": ("clean.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert blocked.status_code == 503
