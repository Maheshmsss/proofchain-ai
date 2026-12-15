# Deployment readiness

**Status: NOT READY.**

Current blockers:

1. System Python has no `pyodbc`; the project venv does. Production runtime packaging still needs validation.
2. Authentication, authorization, tenant isolation, and secure production CORS are not implemented.
3. Frontend operations are partially integrated, but detail/history flows, association pickers, graph review controls, server pagination, and report exports remain incomplete.
4. There is no migration framework, CI workflow, Dockerfile/Compose configuration, or tested backup/recovery procedure.
5. AI/RAG/LangGraph/MCP, observability, evaluation, and report exports are not implemented in repository source.
6. A dedicated SQL Server test database is not configured for repeatable CI, although all five CRUD/session integration tests passed locally in explicit outer-transaction rollback mode.

The repository now includes `.env.example`, a dependency manifest, environment-driven database/storage configuration, and liveness/readiness endpoints as preparation work. No deployment or production migration has been performed.

## SQL Server verification (2026-12-11)

- SQL Server default instance `MSSQLSERVER`: **RUNNING**.
- Python: system interpreter and project venv are both Python 3.14.0. The system interpreter has no `pyodbc`; the repository venv has `pyodbc 5.5.0`.
- ODBC drivers: Microsoft ODBC Driver 17.10.6.1 and 18.5.2.1 are installed. The configured Driver 18 is available in the project venv.
- Project venv package versions: FastAPI 0.165.2, SQLAlchemy 2.1.10, Pydantic 2.14.4, Uvicorn 0.56.0, and pyodbc 5.5.0. `requirements.txt` pins older/different versions (including pyodbc 5.3.0); recreate-and-install compatibility has not been verified.
- SQLAlchemy connection using the project venv to `ProofChainAI`: **PASS**. `SELECT 1` passes through both an Engine Connection and ORM Session; `DB_NAME()` confirms the target; transport is **Shared memory**.
- Commit/rollback probe: **PASS** using a connection-scoped `#temp` table. One inserted row was committed, a second insert was rolled back, and only the committed row remained. The temporary table was dropped before disconnect; no permanent application table or row was written.
- `/ready` from the project venv: **HTTP 200**, database available. `/ready` from system Python: unavailable because that interpreter cannot import `pyodbc`.
- Sandbox-local connection attempts failed due the restricted Windows security/network context; the same read-only connection probe passed outside that sandbox. Do not interpret the sandbox error as a SQL Server outage.
- TCP/IP `Enabled=0` in the default instance registry and `localhost:1433` does not accept TCP. This does not block the verified local app path, which negotiated Shared memory. Remote clients need TCP/IP configured before they can connect.

Use the project venv when running the backend:

```powershell
Set-Location D:\proofchain-ai
.\venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

To enable TCP/IP for remote development clients, run the following in an elevated PowerShell only when remote TCP access is required. This changes SQL Server network settings and restarts the service; it is not necessary for the verified local Shared memory connection.

```powershell
$tcpKey = 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\MSSQL17.MSSQLSERVER\MSSQLServer\SuperSocketNetLib\Tcp'
Set-ItemProperty -LiteralPath $tcpKey -Name Enabled -Value 1
$ipAllKey = Join-Path $tcpKey 'IPAll'
Set-ItemProperty -LiteralPath $ipAllKey -Name TcpPort -Value '1433'
Set-ItemProperty -LiteralPath $ipAllKey -Name TcpDynamicPorts -Value ''
Restart-Service -Name MSSQLSERVER
Test-NetConnection -ComputerName localhost -Port 1433
```

No SQL Server service configuration was changed during this work.
