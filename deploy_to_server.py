import os
import sys
import time
import paramiko

# Server Connection Details
SERVER_IP = "101.33.253.150"
SSH_USER = "root"
SSH_PASS = "Inweidi520"

# Target Directories
REMOTE_DIR = "/usr/share/nginx/html/musicai"

# Files to upload (relative to local workspace)
FILES_TO_UPLOAD = [
    "index.html",
    "login.html",
    "style.css",
    "app.js",
    "audio_processor.py",
    "server.py",
    "wzlogo.png",
    "requirements.txt"
]

def run_remote_command(ssh_client, cmd):
    print(f"Executing: {cmd}")
    stdin, stdout, stderr = ssh_client.exec_command(cmd)
    
    # Wait for completion
    exit_status = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', errors='ignore')
    err = stderr.read().decode('utf-8', errors='ignore')
    
    if exit_status != 0:
        print(f"[ERROR] Command failed with exit status {exit_status}")
        if out: print(f"STDOUT: {out}")
        if err: print(f"STDERR: {err}")
        return False, out, err
    else:
        print("[OK]")
        return True, out, err

def main():
    print("=== Starting 惟泽音乐 (JCAI) Production Deployment ===")
    
    # 1. Connect SSH
    print(f"Connecting to {SERVER_IP} via SSH...")
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(SERVER_IP, username=SSH_USER, password=SSH_PASS, timeout=15)
        print("[OK] SSH connected.")
    except Exception as e:
        print(f"[FAIL] SSH connection failed: {e}")
        sys.exit(1)
        
    # 2. Setup SFTP
    print("Initializing SFTP client...")
    sftp = ssh.open_sftp()
    print("[OK]")
    
    try:
        # 3. Detect Server OS & Install python3/pip3/ffmpeg
        print("Detecting server environment & package manager...")
        success, out, err = run_remote_command(ssh, "which apt-get")
        has_apt = success
        
        print("Installing system packages (python3, pip3, ffmpeg)...")
        if has_apt:
            # Debian/Ubuntu
            run_remote_command(ssh, "apt-get update -y")
            run_remote_command(ssh, "apt-get install -y python3 python3-pip ffmpeg")
        else:
            # CentOS/RHEL
            run_remote_command(ssh, "yum install -y epel-release")
            run_remote_command(ssh, "yum install -y python3 python3-pip ffmpeg")
            
        # 4. Create Remote Directories
        print(f"Creating remote directory structure: {REMOTE_DIR}...")
        run_remote_command(ssh, f"mkdir -p {REMOTE_DIR}/uploads {REMOTE_DIR}/processed")
        run_remote_command(ssh, f"chmod -R 777 {REMOTE_DIR}/uploads {REMOTE_DIR}/processed")
        
        # 5. Upload files
        print("Uploading project files...")
        local_dir = os.path.dirname(os.path.abspath(__file__))
        for filename in FILES_TO_UPLOAD:
            local_path = os.path.join(local_dir, filename)
            remote_path = f"{REMOTE_DIR}/{filename}"
            if os.path.exists(local_path):
                print(f"Uploading {filename} -> {remote_path}...")
                sftp.put(local_path, remote_path)
            else:
                print(f"[WARNING] Local file {filename} not found, skipping.")
                
        # 6. Generate Production db_config.py on Server
        print("Generating production database configuration...")
        prod_db_config = """# Production MySQL Database Config
DB_HOST = '127.0.0.1'
DB_USER = 'jcmusicaisql'
DB_PASSWORD = 'Jcmusicaisql'
DB_NAME = 'jcmusicaisql'
"""
        db_config_path = f"{REMOTE_DIR}/db_config.py"
        with sftp.open(db_config_path, "w") as f:
            f.write(prod_db_config)
        print("[OK] db_config.py generated on server.")
        
        # 7. Install Python Requirements on Server
        print("Installing Python dependencies on server...")
        # Use python3 -m pip to bypass path issues
        run_remote_command(ssh, f"python3 -m pip install --upgrade pip")
        run_remote_command(ssh, f"python3 -m pip install -r {REMOTE_DIR}/requirements.txt")
        
        # 8. Configure Nginx Reverse Proxy
        print("Searching for Nginx configurations for www.busou.net...")
        success, out, err = run_remote_command(ssh, "grep -rl 'www.busou.net' /etc/nginx/")
        if not success or not out.strip():
            print("[WARNING] Could not find Nginx configuration file for 'www.busou.net'. Trying default locations.")
            # Fallback to standard location or default site
            nginx_configs = ["/etc/nginx/sites-enabled/default", "/etc/nginx/nginx.conf", "/etc/nginx/conf.d/default.conf"]
            config_file = None
            for path in nginx_configs:
                success, _, _ = run_remote_command(ssh, f"test -f {path}")
                if success:
                    config_file = path
                    break
        else:
            config_file = out.strip().split('\n')[0] # pick first match
            
        if config_file:
            print(f"[OK] Found Nginx config file to modify: {config_file}")
            
            # Read remote config file
            with sftp.open(config_file, "r") as f:
                nginx_content = f.read().decode('utf-8', errors='ignore')
                
            # Check if proxy is already configured
            if "/musicai/api/" in nginx_content:
                print("[INFO] Nginx proxy block for /musicai/api/ already exists. Skipping injection.")
            else:
                # We inject location blocks before the closing brace of the main server block
                # First let's check where the server block ends. Since parsing nginx can be complex,
                # we search for server_name .*busou.net and find the next locations.
                # A simple and very robust regex/string injection:
                # We search for "server_name" or "server {" and inject our locations inside
                # Let's locate 'server {' or 'server_name' and inject inside the server block
                location_blocks = """
    # 惟泽音乐 JCAI 静态文件目录隔离
    location /musicai {
        root /usr/share/nginx/html;
        index index.html;
    }

    # 惟泽音乐 JCAI API 隔离反向代理
    location /musicai/api/ {
        proxy_pass http://127.0.0.1:5000/api/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 50M;
    }
"""
                # Find the server_name or server block for injection
                # We look for a line containing www.busou.net and inject right after it, inside the server block
                lines = nginx_content.split('\n')
                injected = False
                for idx, line in enumerate(lines):
                    if "server_name" in line and "busou.net" in line:
                        # Inject right after server_name
                        lines.insert(idx + 1, location_blocks)
                        injected = True
                        break
                
                if not injected:
                    # Fallback: find first 'server {' or inject in typical place
                    for idx, line in enumerate(lines):
                        if "server {" in line:
                            lines.insert(idx + 1, location_blocks)
                            injected = True
                            break
                            
                if injected:
                    new_content = '\n'.join(lines)
                    # Write back config
                    with sftp.open(config_file, "w") as f:
                        f.write(new_content)
                    print("[OK] Nginx location blocks injected successfully.")
                    
                    # Test Nginx and reload
                    print("Testing and reloading Nginx...")
                    success, _, _ = run_remote_command(ssh, "nginx -t")
                    if success:
                        run_remote_command(ssh, "systemctl reload nginx || service nginx reload")
                        print("[OK] Nginx reloaded.")
                    else:
                        print("[FAIL] Nginx configuration test failed. Restoring original.")
                        with sftp.open(config_file, "w") as f:
                            f.write(nginx_content)
                else:
                    print("[ERROR] Could not find insertion point in Nginx config.")
        else:
            print("[ERROR] Nginx configuration file not found, Nginx proxy setup skipped.")
            
        # 9. Create Systemd Service File
        print("Configuring systemd service for Flask backend...")
        service_content = """[Unit]
Description=MusicAI Bypass Processor Flask Backend
After=network.target

[Service]
User=root
WorkingDirectory=/usr/share/nginx/html/musicai
ExecStart=/usr/bin/python3 server.py
Restart=always
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
"""
        service_path = "/etc/systemd/system/musicai.service"
        with sftp.open(service_path, "w") as f:
            f.write(service_content)
        print("[OK] systemd service file created.")
        
        # 10. Reload systemd and start service
        print("Starting and enabling musicai systemd service...")
        run_remote_command(ssh, "systemctl daemon-reload")
        run_remote_command(ssh, "systemctl enable musicai")
        run_remote_command(ssh, "systemctl restart musicai")
        
        # Wait a moment and check status
        time.sleep(2)
        print("Checking Flask service status...")
        success, out, err = run_remote_command(ssh, "systemctl status musicai --no-pager")
        if success:
            print("[SUCCESS] Flask service is active and running!")
        else:
            print("[WARNING] Flask service is not active. Checking systemd logs:")
            run_remote_command(ssh, "journalctl -u musicai -n 20 --no-pager")
            
        print("\n=== Deployment Completed Successfully ===")
        print("Your application is live at: https://www.busou.net/musicai")
        
    except Exception as e:
        print(f"\n[CRITICAL ERROR] Deployment crashed: {e}")
        import traceback
        traceback.print_exc()
    finally:
        sftp.close()
        ssh.close()
        print("Connections closed.")

if __name__ == "__main__":
    main()
