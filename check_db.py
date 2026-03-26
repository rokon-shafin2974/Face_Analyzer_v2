import os
import psycopg2
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

try:
    # Connect to the database
    conn = psycopg2.connect(os.environ.get("DATABASE_URL"))
    c = conn.cursor()
    
    # Fetch all users
    c.execute("SELECT id, username, role, password FROM Users")
    users = c.fetchall()
    
    print("\n=== USERS IN YOUR DATABASE ===")
    if not users:
        print("❌ NO USERS FOUND! The table is completely empty.")
    else:
        for u in users:
            print(f"ID: {u[0]} | Username: '{u[1]}' | Role: '{u[2]}'")
            print(f"Password Hash: {u[3][:25]}... (Truncated for security)")
    print("==============================\n")
    
    c.close()
    conn.close()

except Exception as e:
    print(f"\n❌ DATABASE CONNECTION ERROR: {e}\n")