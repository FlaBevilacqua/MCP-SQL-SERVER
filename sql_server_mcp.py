import asyncio
import json
import os
import re
import pyodbc
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Configuración de la conexión
SERVER = os.getenv("SQL_SERVER", "localhost\\SQLEXPRESS")
SQL_PORT = os.getenv("SQL_PORT")
DEFAULT_DATABASE = "SIGI"
SQL_USER = os.getenv("SQL_USER")
SQL_PASSWORD = os.getenv("SQL_PASSWORD")

if not SQL_USER or not SQL_PASSWORD:
    raise ValueError("SQL_USER y SQL_PASSWORD deben estar configurados como variables de entorno")

app = Server("sql-server-mcp")

def build_server_candidates() -> list[str]:
    """Construye endpoints de conexión para reducir fallos por descubrimiento de instancia."""
    candidates = []

    if SQL_PORT:
        base_server = SERVER.split("\\")[0] if "\\" in SERVER else SERVER
        candidates.append(f"tcp:{base_server},{SQL_PORT}")

    candidates.append(SERVER)

    if "\\" in SERVER:
        host, instance = SERVER.split("\\", 1)
        if host.lower() in ("localhost", "127.0.0.1", ".", "(local)"):
            candidates.extend([
                f"127.0.0.1\\{instance}",
                f".\\{instance}",
                f"(local)\\{instance}"
            ])

    seen = set()
    unique_candidates = []
    for candidate in candidates:
        if candidate not in seen:
            seen.add(candidate)
            unique_candidates.append(candidate)

    return unique_candidates

def is_read_only_query(query: str) -> bool:
    """Valida que la consulta sea de solo lectura."""
    normalized = query.strip().lower()
    if not normalized:
        return False

    forbidden = (
        "insert", "update", "delete", "merge", "drop", "alter", "create",
        "truncate", "exec", "execute", "grant", "revoke", "deny"
    )
    return not any(re.search(rf"\b{keyword}\b", normalized) for keyword in forbidden)

def execute_query(database: str, query: str):
    """Ejecuta una consulta SQL y devuelve los resultados"""
    attempt_errors = []

    for server_candidate in build_server_candidates():
        try:
            conn_str = (
                f'DRIVER={{ODBC Driver 17 for SQL Server}};'
                f'SERVER={server_candidate};'
                f'DATABASE={database};'
                f'UID={SQL_USER};'
                f'PWD={SQL_PASSWORD};'
                f'TrustServerCertificate=yes;'
                f'Connection Timeout=4;'
            )

            conn = pyodbc.connect(conn_str)
            cursor = conn.cursor()
            cursor.execute(query)

            # Obtener nombres de columnas
            columns = [column[0] for column in cursor.description] if cursor.description else []

            # Obtener resultados
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))

            conn.close()

            return {
                "success": True,
                "serverUsed": server_candidate,
                "rowCount": len(results),
                "columns": columns,
                "data": results
            }
        except Exception as e:
            attempt_errors.append({
                "server": server_candidate,
                "error": str(e)
            })

    return {
        "success": False,
        "error": "No se pudo conectar a SQL Server con ninguno de los endpoints probados.",
        "attempts": attempt_errors,
        "hint": "Si usas instancia nombrada, configura SQL_PORT con el puerto TCP fijo (ej. 1433 o el que tenga SQLEXPRESS)."
    }

@app.list_tools()
async def list_tools() -> list[Tool]:
    """Lista las herramientas disponibles"""
    return [
        Tool(
            name="query_sql_server",
            description="Ejecuta una consulta SQL en SQL Server. Usa esto para consultar bases de datos, tablas, obtener datos, etc.",
            inputSchema={
                "type": "object",
                "properties": {
                    "database": {
                        "type": "string",
                        "description": f"Nombre de la base de datos (default: {DEFAULT_DATABASE})",
                        "default": DEFAULT_DATABASE
                    },
                    "query": {
                        "type": "string",
                        "description": "Consulta SQL a ejecutar (ej: SELECT TOP 5 * FROM Person.Person)"
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="list_databases",
            description="Lista todas las bases de datos disponibles en SQL Server",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="list_tables",
            description="Lista todas las tablas de una base de datos específica",
            inputSchema={
                "type": "object",
                "properties": {
                    "database": {
                        "type": "string",
                        "description": f"Nombre de la base de datos (default: {DEFAULT_DATABASE})",
                        "default": DEFAULT_DATABASE
                    }
                }
            }
        )
    ]

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Ejecuta las herramientas"""
    
    if name == "query_sql_server":
        database = arguments.get("database", DEFAULT_DATABASE)
        query = arguments["query"]

        if not is_read_only_query(query):
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": False,
                    "error": "Solo se permiten consultas de lectura (SELECT)."
                }, indent=2, default=str)
            )]

        result = execute_query(database, query)
        
        return [TextContent(
            type="text",
            text=json.dumps(result, indent=2, default=str)
        )]
    
    elif name == "list_databases":
        query = "SELECT name FROM sys.databases ORDER BY name"
        result = execute_query("master", query)
        
        return [TextContent(
            type="text",
            text=json.dumps(result, indent=2, default=str)
        )]
    
    elif name == "list_tables":
        database = arguments.get("database", DEFAULT_DATABASE)
        query = """
        SELECT 
            TABLE_SCHEMA + '.' + TABLE_NAME as FullTableName,
            TABLE_SCHEMA as SchemaName,
            TABLE_NAME as TableName
        FROM INFORMATION_SCHEMA.TABLES 
        WHERE TABLE_TYPE = 'BASE TABLE'
        ORDER BY TABLE_SCHEMA, TABLE_NAME
        """
        result = execute_query(database, query)
        
        return [TextContent(
            type="text",
            text=json.dumps(result, indent=2, default=str)
        )]
    
    else:
        raise ValueError(f"Unknown tool: {name}")

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())

if __name__ == "__main__":
    asyncio.run(main())