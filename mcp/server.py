from fastmcp import FastMCP
import requests
import psycopg
import os

mcp = FastMCP("SDN Cloud Datacenter")

RYU_URL = "http://127.0.0.1:8080"
AI_URL = "http://127.0.0.1:9102"

DB_CONFIG = {
    "host": "localhost",
    "dbname": "sdn_datacenter",
    "user": "sdn_user",
    "password": os.getenv("DB_PASSWORD"),
    "port": 5432
}


@mcp.tool()
def get_network_topology():
    """Retrieve discovered SDN switches from the Ryu controller."""
    try:
        response = requests.get(f"{RYU_URL}/stats/switches", timeout=5)
        response.raise_for_status()
        return {"switches": response.json()}
    except requests.RequestException as e:
        return {"error": str(e)}


@mcp.tool()
def get_registered_services():
    """Retrieve registered cloud services from PostgreSQL."""
    try:
        with psycopg.connect(**DB_CONFIG) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, name, type, host, ip, port FROM services"
                )
                rows = cur.fetchall()

        return [
            {
                "id": r[0],
                "name": r[1],
                "type": r[2],
                "host": r[3],
                "ip": r[4],
                "port": r[5]
            }
            for r in rows
        ]
    except Exception as e:
        return {"error": str(e)}


@mcp.tool()
def get_congestion_status():
    """Retrieve AI traffic and congestion predictions."""
    try:
        response = requests.get(f"{AI_URL}/metrics", timeout=5)
        response.raise_for_status()

        metrics = [
            line for line in response.text.splitlines()
            if line.startswith("ai_current_traffic_mbps{")
            or line.startswith("ai_predicted_traffic_mbps{")
            or line.startswith("ai_congestion_status{")
        ]

        return {"ai_metrics": metrics}

    except requests.RequestException as e:
        return {"error": str(e)}


if __name__ == "__main__":
    mcp.run()

