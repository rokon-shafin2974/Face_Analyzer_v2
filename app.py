import os
import psycopg2
import psycopg2.extras
import time
import csv
import io
from flask import Flask, request, jsonify, session, redirect, send_from_directory, Response
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from dotenv import load_dotenv

import google.generativeai as genai
from PIL import Image

load_dotenv()

app = Flask(__name__, static_folder='public', static_url_path='')
app.secret_key = os.environ.get("SECRET_KEY", "fallback_dev_key")

DATABASE_URL = os.environ.get("DATABASE_URL")
UPLOAD_FOLDER = os.path.join('public', 'uploads')
WALLPAPER_FOLDER = os.path.join('public', 'wallpapers')

# Ensure directories exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(WALLPAPER_FOLDER, exist_ok=True)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def get_db_connection():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS Users (id SERIAL PRIMARY KEY, username TEXT UNIQUE, password TEXT, role TEXT);")
    c.execute("CREATE TABLE IF NOT EXISTS Persons (id SERIAL PRIMARY KEY, name TEXT);")
    c.execute("CREATE TABLE IF NOT EXISTS Ratings (id SERIAL PRIMARY KEY, person_id INTEGER, rating REAL, image_path TEXT);")
    
    c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='ratings' AND column_name='image_path';")
    if not c.fetchone():
        c.execute("ALTER TABLE Ratings ADD COLUMN image_path TEXT;")

    c.execute("CREATE TABLE IF NOT EXISTS Settings (key TEXT PRIMARY KEY, value TEXT);")
    c.execute("INSERT INTO Settings (key, value) VALUES ('rating_mode', 'ai') ON CONFLICT (key) DO NOTHING;")
    
    default_bg = "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?q=80&w=1964&auto=format&fit=crop"
    c.execute("INSERT INTO Settings (key, value) VALUES ('bg_url', %s) ON CONFLICT (key) DO NOTHING;", (default_bg,))
    
    c.execute("SELECT * FROM Users WHERE username = 'shafin'")
    if not c.fetchone():
        hashed_pw = generate_password_hash('29743115')
        c.execute("INSERT INTO Users (username, password, role) VALUES ('shafin', %s, 'admin')", (hashed_pw,))
    
    conn.commit()
    c.close()
    conn.close()

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or session.get('role') != 'admin':
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def index():
    return redirect('/login.html')

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    conn = get_db_connection()
    c = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    c.execute("SELECT id, password, role FROM Users WHERE username=%s", (data.get('username'),))
    user = c.fetchone()
    conn.close()

    if user and check_password_hash(user['password'], data.get('password')):
        session['user_id'] = user['id']
        session['role'] = user['role']
        return jsonify({"status": "success", "role": user['role']})
    return jsonify({"error": "Invalid username or password"}), 401

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"status": "success"})

# --- BACKGROUND API ROUTES ---

@app.route('/api/settings/background', methods=['GET'])
def get_background():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT value FROM Settings WHERE key = 'bg_url'")
    row = c.fetchone()
    conn.close()
    return jsonify({"bg_url": row[0] if row else ''})

@app.route('/api/settings/background', methods=['POST'])
@admin_required
def set_background():
    bg_url = request.json.get('bg_url')
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("UPDATE Settings SET value = %s WHERE key = 'bg_url'", (bg_url,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success"})

@app.route('/api/settings/background/upload', methods=['POST'])
@admin_required
def upload_background():
    if 'wallpaper' not in request.files:
        return jsonify({"error": "No file provided"}), 400
    file = request.files['wallpaper']
    if file.filename == '':
        return jsonify({"error": "No file selected"}), 400
    if file:
        filename = secure_filename(file.filename)
        unique_filename = f"{int(time.time())}_{filename}"
        file_path = os.path.join(WALLPAPER_FOLDER, unique_filename)
        file.save(file_path)
        
        bg_url = f"/wallpapers/{unique_filename}"
        
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("UPDATE Settings SET value = %s WHERE key = 'bg_url'", (bg_url,))
        conn.commit()
        conn.close()
        
        return jsonify({"status": "success", "bg_url": bg_url})

@app.route('/api/settings/backgrounds/local', methods=['GET'])
@admin_required
def get_local_wallpapers():
    files = []
    if os.path.exists(WALLPAPER_FOLDER):
        for filename in os.listdir(WALLPAPER_FOLDER):
            files.append(f"/wallpapers/{filename}")
    return jsonify(files)

@app.route('/api/settings/backgrounds/local', methods=['DELETE'])
@admin_required
def delete_local_wallpaper():
    bg_url = request.json.get('bg_url')
    if not bg_url or not bg_url.startswith('/wallpapers/'):
        return jsonify({"error": "Invalid file path"}), 400
    
    filename = bg_url.replace('/wallpapers/', '')
    file_path = os.path.join(WALLPAPER_FOLDER, secure_filename(filename))
    
    if os.path.exists(file_path):
        os.remove(file_path)
        
        # Reset to default if active wallpaper is deleted
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT value FROM Settings WHERE key = 'bg_url'")
        current_bg = c.fetchone()[0]
        if current_bg == bg_url:
            c.execute("UPDATE Settings SET value = %s WHERE key = 'bg_url'", ("#0d0d0d",))
        conn.commit()
        conn.close()
        
        return jsonify({"status": "success"})
    return jsonify({"error": "File not found"}), 404

# --- END BACKGROUND ROUTES ---

@app.route('/api/settings/mode', methods=['GET'])
@login_required
def get_mode():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT value FROM Settings WHERE key = 'rating_mode'")
    row = c.fetchone()
    conn.close()
    return jsonify({"mode": row[0] if row else 'ai', "role": session.get('role')})

@app.route('/api/settings/mode', methods=['POST'])
@admin_required
def set_mode():
    mode = request.json.get('mode')
    if mode not in ['manual', 'ai']:
        return jsonify({"error": "Invalid mode"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("UPDATE Settings SET value = %s WHERE key = 'rating_mode'", (mode,))
    conn.commit()
    conn.close()
    return jsonify({"status": "success", "mode": mode})

@app.route('/api/rate', methods=['POST'])
@login_required
def rate():
    name = request.form.get('name')
    image_files = request.files.getlist('images')
    manual_ratings = request.form.getlist('ratings')

    if not image_files or not name:
        return jsonify({"error": "Missing data"}), 400

    conn = get_db_connection()
    c = conn.cursor()
    
    c.execute("SELECT id FROM Persons WHERE name = %s", (name,))
    row = c.fetchone()
    p_id = row[0] if row else None
    if not p_id:
        c.execute("INSERT INTO Persons (name) VALUES (%s) RETURNING id", (name,))
        p_id = c.fetchone()[0]

    c.execute("SELECT value FROM Settings WHERE key = 'rating_mode'")
    mode = c.fetchone()[0]

    results = []
    
    for i, img_file in enumerate(image_files):
        if img_file.filename == '': continue
        
        filename = secure_filename(img_file.filename)
        file_path = os.path.join(UPLOAD_FOLDER, filename)
        img_file.save(file_path)
        db_path = f"/uploads/{filename}"

        current_rating = 0.0

        if mode == 'ai':
            try:
                model = genai.GenerativeModel('gemini-1.5-flash')
                img = Image.open(file_path).convert('RGB')
                prompt = "Rate the visual quality and clarity of this specific image on a scale of 1.0 to 10.0. Reply with ONLY the number."
                
                response = model.generate_content([prompt, img])
                current_rating = float(response.text.strip())
                time.sleep(5) 
            except Exception as e:
                return jsonify({"error": f"AI Error on {filename}: {str(e)}"}), 500
        else:
            if manual_ratings and i < len(manual_ratings):
                current_rating = float(manual_ratings[i])
            else:
                current_rating = float(request.form.get('rating') or 0)

        c.execute("INSERT INTO Ratings (person_id, rating, image_path) VALUES (%s, %s, %s)", (p_id, current_rating, db_path))
        results.append({"file": filename, "rating": current_rating})

    conn.commit()
    c.close()
    conn.close()

    return jsonify({"status": "success", "processed": results})

@app.route('/api/data', methods=['GET'])
@login_required
def get_data():
    conn = get_db_connection()
    c = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    query = """
        SELECT p.id as id, p.name as name, ROUND(CAST(AVG(r.rating) AS numeric), 2) as rating 
        FROM Ratings r JOIN Persons p ON r.person_id = p.id 
        GROUP BY p.id, p.name ORDER BY p.id DESC
    """
    c.execute(query)
    data = c.fetchall()
    conn.close()
    for row in data:
        row['rating'] = float(row['rating']) if row['rating'] else 0.0
    return jsonify(data)

@app.route('/api/export', methods=['GET'])
@admin_required
def export_csv():
    conn = get_db_connection()
    c = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    query = """
        SELECT p.id, p.name, ROUND(CAST(AVG(r.rating) AS numeric), 2) as avg_rating 
        FROM Ratings r JOIN Persons p ON r.person_id = p.id 
        GROUP BY p.id, p.name ORDER BY p.id DESC
    """
    c.execute(query)
    data = c.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Name', 'Average Rating'])
    for row in data:
         writer.writerow([row['id'], row['name'], row['avg_rating']])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=face_analyzer_data.csv"}
    )

@app.route('/api/users/add', methods=['POST'])
@admin_required
def add_user():
    data = request.json
    hashed_pw = generate_password_hash(data['password'])
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("INSERT INTO Users (username, password, role) VALUES (%s, %s, %s)", (data['username'], hashed_pw, data['role']))
        conn.commit()
        return jsonify({"status": "success"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": "Username might already exist."}), 400
    finally:
        c.close()
        conn.close()

@app.route('/api/data/<int:person_id>', methods=['DELETE'])
@admin_required
def delete_person(person_id):
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM Ratings WHERE person_id = %s", (person_id,))
        c.execute("DELETE FROM Persons WHERE id = %s", (person_id,))
        conn.commit()
        return jsonify({"status": "success"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        c.close()
        conn.close()

@app.route('/api/users', methods=['GET'])
@admin_required
def get_users():
    conn = get_db_connection()
    c = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    c.execute("SELECT id, username, role FROM Users ORDER BY id ASC")
    users = c.fetchall()
    conn.close()
    return jsonify(users)

@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    if user_id == session.get('user_id'):
        return jsonify({"error": "You cannot delete your currently active account!"}), 400
        
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM Users WHERE id = %s", (user_id,))
        conn.commit()
        return jsonify({"status": "success"})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        c.close()
        conn.close()

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 8000))
    print(f"🚀 Flask Server Online on Port {port}")
    app.run(host="0.0.0.0", port=port, debug=True)