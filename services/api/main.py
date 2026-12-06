from fastapi import FastAPI, HTTPException
import psycopg2
from psycopg2.extras import RealDictCursor

app = FastAPI(title="SDN Cloud Data Center API")

# PostgreSQL connection
def get_db_connection():
    try:
        conn = psycopg2.connect(
            host="10.0.0.254",
            database="sdn_datacenter",
            user="sdn_user",
            password="sdn_password",
            port=5432
        )
        return conn
    except Exception as e:
        print("Database connection error:", e)
        raise HTTPException(status_code=500, detail="Database connection failed")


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


# Retrieve all services from PostgreSQL
@app.get("/services")
def get_services():
    conn = get_db_connection()

    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute("SELECT * FROM services ORDER BY id")
        services = cursor.fetchall()
        return {"services": services}

    finally:
        cursor.close()
        conn.close()


# Add a service to PostgreSQL
@app.post("/services")
def add_service(service: dict):
    conn = get_db_connection()

    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)

        cursor.execute(
            """
            INSERT INTO services
            (service_name, service_type, host_name, ip_address, port)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                service["service_name"],
                service["service_type"],
                service["host_name"],
                service["ip_address"],
                service["port"]
            )
        )

        new_service = cursor.fetchone()
        conn.commit()

        return {"message": "Service added successfully", "service": new_service}

    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        cursor.close()
        conn.close()
