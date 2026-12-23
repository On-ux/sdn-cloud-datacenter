from fastapi import FastAPI, HTTPException
import psycopg2
import os
from psycopg2.extras import RealDictCursor

app = FastAPI(title="SDN Cloud Data Center API")


def get_db_connection():
    try:
        return psycopg2.connect(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            database=os.getenv("DB_NAME", "sdn_datacenter"),
            user=os.getenv("DB_USER", "sdn_user"),
            password=os.environ["DB_PASSWORD"],
            port=5432
        )
    except Exception as e:
        print("Database connection error:", e)
        raise HTTPException(
            status_code=500,
            detail="Database connection failed"
        )


@app.get("/")
def home():
    return {
        "message": "Welcome to SDN Cloud Data Center",
        "service": "API",
        "host": "h3",
        "status": "running"
    }


@app.get("/network")
def network():
    return {
        "topology": "Leaf-Spine",
        "spines": 2,
        "leaves": 3,
        "hosts": 6,
        "controller": "Ryu"
    }


@app.get("/services")
def get_services():
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("SELECT * FROM services ORDER BY id")
            services = cursor.fetchall()

        return {"services": services}

    finally:
        conn.close()


@app.post("/services")
def add_service(service: dict):
    conn = get_db_connection()

    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO services (name, type, host, ip, port)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    service["name"],
                    service["type"],
                    service["host"],
                    service["ip"],
                    service["port"]
                )
            )

            new_service = cursor.fetchone()

        conn.commit()

        return {
            "message": "Service added successfully",
            "service": new_service
        }

    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        conn.close()
