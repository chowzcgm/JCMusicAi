import os
import sys
import uuid
from flask import Flask, request, jsonify, send_from_directory, abort
from flask_cors import CORS
from audio_processor import AudioProcessor

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# Ensure absolute paths for upload and processed folders in workspace
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
PROCESSED_FOLDER = os.path.join(BASE_DIR, 'processed')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(PROCESSED_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {'mp3', 'wav', 'ogg', 'flac', 'm4a', 'aac'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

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
        
        'apply_transient_softener': data.get('apply_transient_softener', True),
        'transient_softness': float(data.get('transient_softness', 0.6)),
        
        'gain_humanizer': data.get('gain_humanizer', True),
        'gain_intensity': float(data.get('gain_intensity', 0.5)),
        
        'noise_mask': data.get('noise_mask', False),
        'noise_volume': float(data.get('noise_volume', 0.002)),
        'noise_type': data.get('noise_type', 'pink'),
        
        'singer_humanizer': data.get('singer_humanizer', True),
        'saturation_drive': float(data.get('saturation_drive', 1.3)),
        
        'high_exciter': data.get('high_exciter', False),
        'high_exciter_db': float(data.get('high_exciter_db', 2.0)),
        
        'bass_booster': data.get('bass_booster', True),
        'bass_boost_db': float(data.get('bass_boost_db', 2.5)),
        
        'stereo_widener': data.get('stereo_widener', True),
        'stereo_width': float(data.get('stereo_width', 1.25)),
        
        'transcode_mp3': data.get('transcode_mp3', False),
        'mp3_bitrate': data.get('mp3_bitrate', '320k'),
        
        'apply_reverb': data.get('apply_reverb', True),
        'reverb_wet': float(data.get('reverb_wet', 0.035)),
        
        'apply_hiss': data.get('apply_hiss', True),
        'hiss_level': float(data.get('hiss_level', 0.0003)),
        
        'out_format': data.get('out_format', 'wav'),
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
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('DEBUG', 'False').lower() in ('true', '1', 'yes')
    app.run(host='0.0.0.0', port=port, debug=debug_mode)
