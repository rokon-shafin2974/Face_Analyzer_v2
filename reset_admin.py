import os
import psycopg2
from werkzeug.security import generate_password_hash
from dotenv import load_dotenv

# Connect to your Neon database
load_dotenv()
DATABASE_URL = os.environ.get("DATABASE_URL")
conn = psycopg2.connect(DATABASE_URL)
c = conn.cursor()

# Generate the fresh, secure password
hashed_pw = generate_password_hash('29743115')

# Force-update the database
c.execute("SELECT id FROM Users WHERE username = 'shafin'")
if c.fetchone():
    c.execute("UPDATE Users SET password = %s, role = 'admin' WHERE username = 'shafin'", (hashed_pw,))
    print("✅ Successfully RESET the existing admin account password.")
else:
    c.execute("INSERT INTO Users (username, password, role) VALUES ('shafin', %s, 'admin')", (hashed_pw,))
    print("✅ Successfully CREATED a brand new admin account.")

conn.commit()
c.close()
conn.close()