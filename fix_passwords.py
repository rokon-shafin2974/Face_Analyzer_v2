import os
import psycopg2
from werkzeug.security import generate_password_hash
from dotenv import load_dotenv

load_dotenv()
conn = psycopg2.connect(os.environ.get("DATABASE_URL"))
c = conn.cursor()

# Fetch all users
c.execute("SELECT id, password FROM Users")
users = c.fetchall()

for user in users:
    user_id = user[0]
    plain_password = user[1]
    
    # Check if the password is NOT hashed yet
    if not plain_password.startswith('scrypt:') and not plain_password.startswith('pbkdf2:'):
        hashed_pw = generate_password_hash(plain_password)
        c.execute("UPDATE Users SET password = %s WHERE id = %s", (hashed_pw, user_id))
        print(f"✅ Fixed password for User ID: {user_id}")

conn.commit()
c.close()
conn.close()
print("🎉 All passwords are now securely hashed and ready for login!")