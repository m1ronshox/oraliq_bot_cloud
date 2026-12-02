param(
    [ValidateSet("sqlite", "postgres")]
    [string]$Mode = "sqlite"
)

$ErrorActionPreference = "Stop"
$databaseUrl = $env:DATABASE_URL

if ([string]::IsNullOrWhiteSpace($databaseUrl)) {
    if ($Mode -eq "sqlite") {
        Write-Output "DATABASE_URL=sqlite+aiosqlite:///./dev.db"
    }
    else {
        Write-Output "DATABASE_URL=postgresql+asyncpg://botuser:CHANGE_ME@localhost:5432/cloudbot"
    }
    Write-Output "Set DATABASE_URL in the current process or .env, then run this script again."
    exit 1
}

try {
    if ($Mode -eq "sqlite") {
        Write-Output "DATABASE_URL=sqlite+aiosqlite:///./dev.db"
        if (-not $databaseUrl.StartsWith("sqlite+aiosqlite://")) {
            throw "DATABASE_URL is not a sqlite+aiosqlite URL."
        }
        & alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head failed." }
        Write-Output "SQLite database is ready. Next step: python -m bot.main"
    }
    else {
        if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
            Write-Output "psql was not found on PATH. Install PostgreSQL 16 using its Windows installer and use port 5432."
            throw "PostgreSQL client is unavailable."
        }

        Write-Output "Run once in psql as the postgres user (replace the placeholder only in your local command):"
        Write-Output "CREATE USER botuser WITH PASSWORD '<choose-a-password>';"
        Write-Output "CREATE DATABASE cloudbot OWNER botuser;"
        Write-Output "CREATE DATABASE cloudbot_test OWNER botuser;"

        $match = [regex]::Match($databaseUrl, "^[^:]+://[^@]+@(?<host>[^:/]+)(:(?<port>[0-9]+))?/")
        if (-not $match.Success) { throw "Could not parse the host and port from DATABASE_URL." }
        $hostName = $match.Groups["host"].Value
        $portText = $match.Groups["port"].Value
        if ([string]::IsNullOrWhiteSpace($portText)) { $portText = "5432" }
        $tcp = Test-NetConnection -ComputerName $hostName -Port ([int]$portText) -WarningAction SilentlyContinue
        Write-Output ("TCP reachability {0}:{1}: {2}" -f $hostName, $portText, $tcp.TcpTestSucceeded)
        if (-not $tcp.TcpTestSucceeded) { throw "PostgreSQL TCP connection failed." }
        Write-Output "PostgreSQL is reachable. Next step: alembic upgrade head"
    }
}
catch {
    Write-Error $_.Exception.Message
    Write-Output "Checklist: DATABASE_URL set; database client/service available; TCP port reachable; migrations applied."
    exit 1
}

Write-Output "Checklist: DATABASE_URL set; database reachable; migrations applied."
