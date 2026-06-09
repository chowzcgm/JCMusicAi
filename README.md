# 🎵 JCMusicAi — AI Music Pass-Through & Audio Quality Optimizer

**JCMusicAi** is a professional audio post-processing tool designed to help AI-generated music (from Suno, Udio, etc.) pass platform review systems. It removes AI watermarks, smooths digital artifacts, and enhances overall audio quality through advanced DSP techniques.

> **惟泽音乐工作室 JCAI V3.0** — 专业AI歌曲过审与音质优化工具

## ✨ Features

- **AI Watermark Removal** — High/low-pass filtering removes AI high-frequency signatures; phase modulation breaks Suno/Udio digital fingerprints
- **Speed & Pitch Micro-Shift** — High-fidelity resampling subtly alters speed/pitch, invalidating watermark carrier frequencies
- **Temporal Grid De-alignment** — Organic tempo drift breaks AI's rigid time-grid, defeating temporal classifiers
- **Transient Softening** — Envelope-tracking transient smoothing reduces harsh AI percussion attacks
- **Dynamic Gain Humanizer** — Slow random LFO volume modulation simulates natural vocal dynamics (±0.8dB)
- **Saturation Humanizer** — Tube-style saturation adds warmth and harmonic complexity
- **High-Frequency Exciter** — Compensates for high-pass filtering loss with warm analog-style excitation
- **Bass Enhancement** — Sub-bass saturation for 808s and bass, adding punch and thickness
- **Stereo Widening** — Mid/side stereo field expansion for a professional mastered soundstage
- **Room Micro-Reflection** — Ultra-light early reflections smooth AI temporal block boundaries
- **Tape Hiss Dithering** — ~-60dB low-pass pink noise injects analog dither, covering AI's digital voids
- **Noise Masking** — Optional pink/white/vinyl noise injection disrupts spectral detectors
- **Dual Transcoding** — Intermediate lossy re-encoding to thoroughly destroy phase watermarks
- **A/B Waveform Comparison** — Side-by-side original vs. processed waveform visualization with synchronized playback

## 🛠 Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Vanilla JavaScript, WaveSurfer.js 7, FontAwesome 6 |
| **Backend** | Python Flask, Flask-CORS |
| **Audio DSP** | NumPy, SciPy (Butterworth filters, FFT convolution), PyDub |
| **Database** | MySQL (optional, for user auth — disabled by default) |

## 🚀 Quick Start

### Prerequisites

- Python 3.8+
- FFmpeg (required by PyDub for audio decoding)

### Installation

```bash
# Clone the repository
git clone https://github.com/chowzcgm/JCMusicAi.git
cd JCMusicAi

# Install dependencies
pip install -r requirements.txt

# (Optional) For user authentication, copy and configure the database config
cp db_config.example.py db_config.py
# Edit db_config.py with your MySQL credentials
```

### Run

```bash
python server.py
```

Then open **http://localhost:5000** in your browser.

### On Windows

Double-click `run_app.bat` or run:

```bash
python server.py
```

## 📁 Project Structure

```
JCMusicAi/
├── server.py              # Flask API backend
├── audio_processor.py     # Core DSP audio processing engine
├── app.js                 # Frontend application logic
├── index.html             # Main web interface
├── style.css              # UI styles
├── requirements.txt       # Python dependencies
├── db_config.example.py   # Database config template
├── deploy_to_server.py    # Automated deployment script
├── setup_server.py        # Production server setup
├── ftp_upload.py          # FTP deployment utility
├── run_app.bat            # Windows quick-start script
├── uploads/               # Uploaded audio files (gitignored)
├── processed/             # Processed output files (gitignored)
└── LICENSE                # Apache License 2.0
```

## 🔧 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/upload` | Upload an audio file |
| `POST` | `/api/process` | Process uploaded audio with given parameters |
| `GET` | `/api/uploads/<filename>` | Serve uploaded file |
| `GET` | `/api/processed/<filename>` | Serve processed file |

## 🎛 Processing Parameters

The `/api/process` endpoint accepts a JSON body with the following parameters:

| Parameter | Type | Default | Description |
|---|---|---|---|
| `watermark_eraser` | bool | `true` | Enable AI watermark removal |
| `eraser_intensity` | float | `0.5` | Watermark eraser strength (0.1–1.0) |
| `speed_shift` | float | `1.015` | Speed/pitch shift ratio (0.96–1.04) |
| `temporal_drift` | bool | `true` | Enable temporal grid de-alignment |
| `drift_intensity` | float | `0.5` | Drift intensity (0.1–1.0) |
| `apply_transient_softener` | bool | `true` | Enable transient softening |
| `transient_softness` | float | `0.6` | Softening strength (0.1–1.0) |
| `gain_humanizer` | bool | `true` | Enable dynamic gain humanizer |
| `gain_intensity` | float | `0.5` | Gain modulation intensity (0.1–1.0) |
| `singer_humanizer` | bool | `true` | Enable saturation humanizer |
| `saturation_drive` | float | `1.3` | Saturation drive (1.0–3.0) |
| `high_exciter` | bool | `false` | Enable high-frequency exciter |
| `high_exciter_db` | float | `2.0` | High-frequency boost in dB (0–5) |
| `bass_booster` | bool | `true` | Enable bass booster |
| `bass_boost_db` | float | `2.5` | Bass boost in dB (0–6) |
| `stereo_widener` | bool | `true` | Enable stereo widener |
| `stereo_width` | float | `1.25` | Stereo width multiplier (1.0–1.5) |
| `apply_reverb` | bool | `true` | Enable micro-reverb |
| `reverb_wet` | float | `0.035` | Reverb wet level (0.01–0.10) |
| `apply_hiss` | bool | `true` | Enable tape hiss dithering |
| `hiss_level` | float | `0.0003` | Hiss level (0.0001–0.002) |
| `noise_mask` | bool | `false` | Enable noise masking |
| `noise_volume` | float | `0.002` | Noise volume (0.0005–0.008) |
| `noise_type` | string | `"pink"` | Noise type: `pink`, `white`, `vinyl` |
| `transcode_mp3` | bool | `false` | Enable intermediate MP3 re-encoding |
| `mp3_bitrate` | string | `"320k"` | Intermediate MP3 bitrate |
| `out_format` | string | `"wav"` | Output format: `wav` or `mp3` |
| `final_bitrate` | string | `"320k"` | Final MP3 export bitrate |

## 🌐 Deployment

See the deployment scripts for automated production setup:

- `deploy_to_server.py` — Full automated deployment via SSH
- `setup_server.py` — Server-side environment configuration
- `ftp_upload.py` — Simple FTP file upload

Configure deployment via environment variables:

```bash
export DEPLOY_SERVER_IP="your.server.ip"
export DEPLOY_SSH_USER="root"
export DEPLOY_SSH_PASS="your_password"
export DEPLOY_SITE_DOMAIN="your-domain.com"
export DB_USER="db_user"
export DB_PASSWORD="db_password"
export DB_NAME="db_name"
```

## 📄 License

This project is licensed under the Apache License 2.0 — see the [LICENSE](LICENSE) file for details.

## 👤 Author

**chowzcgm** (Jason) — 惟泽音乐工作室

---

*Built with ❤️ for musicians who want their AI-assisted creations to sound indistinguishable from human productions.*
