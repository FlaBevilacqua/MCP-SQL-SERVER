import asyncio
import json
import pyodbc
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Configuración de la conexión
SERVER = "localhost\\SQLEXPRESS"
DEFAULT_DATABASE = "AdventureWorks2019"

app = Server("sql-server-mcp")

def execute_query(database: str, query: str):
    """Ejecuta una consulta SQL y devuelve los resultados"""
    try:
        conn_str = (
            f'DRIVER={{ODBC Driver 17 for SQL Server}};'
            f'SERVER={SERVER};'
            f'DATABASE={database};'
            f'Trusted_Connection=yes;'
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
            "rowCount": len(results),
            "columns": columns,
            "data": results
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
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