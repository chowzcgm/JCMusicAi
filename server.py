import os
import uuid
import pymysql
import pymysql.cursors
from flask import Flask, request, jsonify, send_from_directory, abort, session, redirect
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from audio_processor import AudioProcessor

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)
app.secret_key = 'musicai_secret_session_key_1298'

# Ensure absolute paths for upload and processed folders in workspace
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
PROCESSED_FOLDER = os.path.join(BASE_DIR, 'processed')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(PROCESSED_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'mp3', 'wav', 'ogg', 'flac', 'm4a', 'aac'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# MySQL Database Config (with db_config.py fallback)
try:
    from db_config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME
except ImportError:
    DB_HOST = '127.0.0.1'
    DB_USER = 'root'
    DB_PASSWORD = ''
    DB_NAME = 'musicai'

def init_db():
    # 1. Connect without database to ensure DB exists
    conn = pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        cursorclass=pymysql.cursors.DictCursor
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME} CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci")
        conn.commit()
    except Exception as e:
        print(f"[DB ERROR] Failed to create database: {e}")
        raise e
    finally:
        conn.close()

    # 2. Connect to musicai database to create users table and seed admin
    conn = pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        cursorclass=pymysql.cursors.DictCursor
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    username VARCHAR(50) PRIMARY KEY,
                    password_hash VARCHAR(255) NOT NULL
                )
            ''')
            
            # Check if admin user jason exists
            cursor.execute("SELECT * FROM users WHERE username = %s", ('jason',))
            if not cursor.fetchone():
                hashed_pass = generate_password_hash('Inweidi520')
                cursor.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s)", ('jason', hashed_pass))
                print("[DB INFO] Seeded default admin user 'jason'")
        conn.commit()
    except Exception as e:
        print(f"[DB ERROR] Failed to initialize table: {e}")
        raise e
    finally:
        conn.close()
    print("[DB INFO] MySQL Database initialized successfully.")

def get_db_connection():
    return pymysql.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        cursorclass=pymysql.cursors.DictCursor
    )

@app.before_request
def check_login():
    # Allowed public endpoints
    allowed_routes = ['/login.html', '/api/login', '/style.css', '/favicon.ico']
    
    # Bypass for allowed paths
    if request.path in allowed_routes or request.path.startswith('/static/'):
        return
        
    if 'username' not in session:
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Unauthorized, please login'}), 401
        return redirect('/login.html')

@app.route('/')
def index():
    if 'username' not in session:
        return redirect('/login.html')
    return send_from_directory('.', 'index.html')

@app.route('/login.html')
def login_page():
    if 'username' in session:
        return redirect('/')
    return send_from_directory('.', 'login.html')

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json or {}
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Username and password are required'}), 400
        
    try:
        conn = get_db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT password_hash FROM users WHERE username = %s", (username,))
                row = cursor.fetchone()
        finally:
            conn.close()
            
        if row and check_password_hash(row['password_hash'], password):
            session['username'] = username
            return jsonify({'success': True, 'username': username})
            
        return jsonify({'error': '用户名或密码错误'}), 401
    except Exception as e:
        return jsonify({'error': f'数据库连接失败: {str(e)}'}), 500

@app.route('/api/logout', methods=['POST'])
def logout():
    session.pop('username', None)
    return jsonify({'success': True})

@app.route('/api/current_user', methods=['GET'])
def current_user():
    if 'username' in session:
        return jsonify({'logged_in': True, 'username': session['username']})
    return jsonify({'logged_in': False}), 401

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
    if file and allowed_file(file.filename):
        ext = file.filename.rsplit('.', 1)[1].lower()
        unique_name = f"{uuid.uuid4().hex}.{ext}"
        filepath = os.path.join(UPLOAD_FOLDER, unique_name)
        file.save(filepath)
        
        return jsonify({
            'success': True,
            'original_name': file.filename,
            'filename': unique_name,
            'url': f'api/uploads/{unique_name}'
        })
    return jsonify({'error': 'File type not allowed'}), 400

@app.route('/api/process', methods=['POST'])
def process_audio():
    data = request.json or {}
    filename = data.get('filename')
    
    if not filename:
        return jsonify({'error': 'Filename is required'}), 400
        
    in_path = os.path.join(UPLOAD_FOLDER, filename)
    if not os.path.exists(in_path):
        return jsonify({'error': 'File not found'}), 404
        
    # Parse parameters
    params = {
        'watermark_eraser': data.get('watermark_eraser', True),
        'eraser_intensity': float(data.get('eraser_intensity', 0.5)),
        
        'speed_shift': float(data.get('speed_shift', 1.015)),
        
        'temporal_drift': data.get('temporal_drift', True),
        'drift_intensity': float(data.get('drift_intensity', 0.5)),
        
        'gain_humanizer': data.get('gain_humanizer', True),
        'gain_intensity': float(data.get('gain_intensity', 0.5)),
        
        'noise_mask': data.get('noise_mask', True),
        'noise_volume': float(data.get('noise_volume', 0.002)),
        'noise_type': data.get('noise_type', 'pink'),
        
        'singer_humanizer': data.get('singer_humanizer', True),
        'saturation_drive': float(data.get('saturation_drive', 1.3)),
        
        'high_exciter': data.get('high_exciter', True),
        'high_exciter_db': float(data.get('high_exciter_db', 2.0)),
        
        'bass_booster': data.get('bass_booster', True),
        'bass_boost_db': float(data.get('bass_boost_db', 2.5)),
        
        'stereo_widener': data.get('stereo_widener', True),
        'stereo_width': float(data.get('stereo_width', 1.25)),
        
        'transcode_mp3': data.get('transcode_mp3', True),
        'mp3_bitrate': data.get('mp3_bitrate', '192k'),
        
        'out_format': data.get('out_format', 'mp3'),
        'final_bitrate': data.get('final_bitrate', '320k')
    }
    
    out_format = params['out_format']
    out_filename = f"processed_{uuid.uuid4().hex}.{out_format}"
    out_path = os.path.join(PROCESSED_FOLDER, out_filename)
    
    try:
        processor = AudioProcessor()
        processor.process(in_path, out_path, params)
        
        return jsonify({
            'success': True,
            'processed_filename': out_filename,
            'url': f'api/processed/{out_filename}'
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/uploads/<filename>')
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/api/processed/<filename>')
def serve_processed(filename):
    return send_from_directory(PROCESSED_FOLDER, filename)

if __name__ == '__main__':
    try:
        init_db()
    except Exception as e:
        print(f"[CRITICAL ERROR] Failed to initialize MySQL database: {e}")
        print("Please make sure MySQL service is running in XAMPP.")
    app.run(host='0.0.0.0', port=5000, debug=True)
