import os
from ftplib import FTP

FTP_HOST = "101.33.253.150"
FTP_USER = "jason"
FTP_PASS = "gyjk20240101"
REMOTE_DIR = "/usr/share/nginx/html/musicai"

FILES_TO_UPLOAD = [
    "index.html",
    "login.html",
    "style.css",
    "app.js",
    "audio_processor.py",
    "server.py",
    "wzlogo.png",
    "requirements.txt",
    "setup_server.py",
    "db_config.py"
]

def main():
    print("=== Connecting to FTP Server ===")
    try:
        ftp = FTP(FTP_HOST)
        ftp.login(FTP_USER, FTP_PASS)
        print(f"[OK] Logged in as {FTP_USER}")
    except Exception as e:
        print(f"[FAIL] FTP login failed: {e}")
        return

    try:
        # Try to navigate to directory, create if not exist
        try:
            ftp.cwd(REMOTE_DIR)
            print(f"[OK] Navigated to remote directory: {REMOTE_DIR}")
        except Exception:
            print(f"[INFO] Directory {REMOTE_DIR} not found, trying to create it...")
            # Create directories recursively
            parts = REMOTE_DIR.strip('/').split('/')
            current = ""
            for part in parts:
                current += "/" + part
                try:
                    ftp.mkd(current)
                except Exception:
                    pass # ignore if directory already exists
            ftp.cwd(REMOTE_DIR)
            print(f"[OK] Created and navigated to: {REMOTE_DIR}")

        local_dir = os.path.dirname(os.path.abspath(__file__))
        for filename in FILES_TO_UPLOAD:
            local_path = os.path.join(local_dir, filename)
            if os.path.exists(local_path):
                print(f"Uploading {filename}...")
                with open(local_path, "rb") as f:
                    ftp.storbinary(f"STOR {filename}", f)
                print(f"[OK] {filename} uploaded successfully.")
            else:
                print(f"[WARNING] Local file {filename} not found, skipping.")
                
        print("\n=== FTP Upload Completed Successfully ===")
        
    except Exception as e:
        print(f"[ERROR] FTP transfer error: {e}")
    finally:
        ftp.quit()
        print("FTP connection closed.")

if __name__ == "__main__":
    main()
