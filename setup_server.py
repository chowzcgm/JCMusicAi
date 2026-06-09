import os
import sys
import socket
import re

# Production MySQL Database Config — configure via environment variables
DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_USER = os.environ.get("DB_USER", "musicai_user")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "change_me")
DB_NAME = os.environ.get("DB_NAME", "musicai")

PROD_DB_CONFIG = f"""# Production MySQL Database Config
DB_HOST = '{DB_HOST}'
DB_USER = '{DB_USER}'
DB_PASSWORD = '{DB_PASSWORD}'
DB_NAME = '{DB_NAME}'
"""

def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

def find_free_port(start_port=5000):
    port = start_port
    while port < 65535:
        if not is_port_in_use(port):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(('127.0.0.1', port))
                    return port
            except socket.error:
                pass
        port += 1
    raise RuntimeError("Could not find a free port")

def update_nginx_config(nginx_conf_file, port, site_domain):
    with open(nginx_conf_file, "r", encoding="utf-8", errors="ignore") as f:
        nginx_content = f.read()

    if "/musicai/api/" in nginx_content:
        idx = nginx_content.find("location /musicai/api/")
        if idx != -1:
            end_idx = nginx_content.find("}", idx)
            if end_idx != -1:
                block = nginx_content[idx:end_idx]
                new_block = re.sub(
                    r'proxy_pass\s+http://127\.0\.0\.1:\d+/api/;',
                    f'proxy_pass http://127.0.0.1:{port}/api/;',
                    block
                )
                nginx_content = nginx_content[:idx] + new_block + nginx_content[end_idx:]
                print(f"[OK] Updated existing Nginx reverse proxy port to {port}")
    else:
        location_blocks = f"""
    # JCMusicAi static files
    location /musicai {{
        root /usr/share/nginx/html;
        index index.html;
    }}

    # JCMusicAi API reverse proxy
    location /musicai/api/ {{
        proxy_pass http://127.0.0.1:{port}/api/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 50M;
    }}
"""
        lines = nginx_content.split("\n")
        injected = False
        for idx, line in enumerate(lines):
            if "server_name" in line and site_domain in line:
                lines.insert(idx + 1, location_blocks)
                injected = True
                break

        if not injected:
            for idx, line in enumerate(lines):
                if "server {" in line:
                    lines.insert(idx + 1, location_blocks)
                    injected = True
                    break

        if injected:
            nginx_content = "\n".join(lines)
            print(f"[OK] Injected Nginx proxy config (port {port})")
        else:
            print("[ERROR] Could not find insertion point in Nginx config. Please manually add /musicai/api/ proxy to http://127.0.0.1:" + str(port) + "/api/")
            return False

    with open(nginx_conf_file, "w", encoding="utf-8") as f:
        f.write(nginx_content)
    return True

def main():
    print("=== JCMusicAi Production Server Setup ===")

    # Check root privileges
    if os.geteuid() != 0:
        print("[FAIL] Please run this script as root (e.g. sudo python3 setup_server.py)")
        sys.exit(1)

    REMOTE_DIR = os.environ.get("DEPLOY_REMOTE_DIR", "/usr/share/nginx/html/musicai")
    SITE_DOMAIN = os.environ.get("DEPLOY_SITE_DOMAIN", "example.com")

    # 1. Write production db_config.py
    print("1. Writing production database config...")
    try:
        with open(os.path.join(REMOTE_DIR, "db_config.py"), "w", encoding="utf-8") as f:
            f.write(PROD_DB_CONFIG)
        print("[OK] db_config.py written successfully.")
    except Exception as e:
        print(f"[FAIL] Failed to write db_config.py: {e}")
        sys.exit(1)

    # 2. Setup virtual environment
    print("2. Configuring Python virtual environment...")

    if os.path.exists("/usr/bin/apt-get") or os.path.exists("/usr/sbin/apt-get"):
        os.system("apt-get update -y")
        os.system("apt-get install -y python3-venv python3-pip python3-dev build-essential ffmpeg")
    elif os.path.exists("/usr/bin/yum") or os.path.exists("/usr/sbin/yum"):
        os.system("yum install -y epel-release")
        os.system("yum install -y python3-pip python3-devel ffmpeg")

    venv_dir = os.path.join(REMOTE_DIR, "venv")
    venv_success = False

    try:
        import venv
        print("Creating virtual environment using Python venv module...")
        venv.create(venv_dir, with_pip=True)
        venv_success = True
    except Exception as e:
        print(f"Python venv module failed: {e}, trying command line...")
        res = os.system(f"python3 -m venv {venv_dir}")
        if res == 0:
            venv_success = True
        else:
            print("Command line venv failed, trying virtualenv...")
            os.system("python3 -m pip install --user virtualenv")
            res = os.system(f"python3 -m virtualenv {venv_dir}")
            if res == 0:
                venv_success = True

    # 3. Install requirements
    print("3. Installing Python dependencies...")
    if venv_success and os.path.exists(os.path.join(venv_dir, "bin", "pip")):
        print(f"[OK] Virtual environment created: {venv_dir}")
        pip_path = os.path.join(venv_dir, "bin", "pip")
        python_executable = os.path.join(venv_dir, "bin", "python3")
        os.system(f"{pip_path} install --upgrade pip")
        os.system(f"{pip_path} install -r {os.path.join(REMOTE_DIR, 'requirements.txt')}")
        print("[OK] Virtual environment dependencies installed.")
    else:
        print("[WARNING] Could not use virtual environment, installing globally.")
        os.system("python3 -m pip install --upgrade pip")
        os.system(f"python3 -m pip install --break-system-packages -r {os.path.join(REMOTE_DIR, 'requirements.txt')} || python3 -m pip install -r {os.path.join(REMOTE_DIR, 'requirements.txt')}")
        python_executable = "/usr/bin/python3"

    # 4. Find free port
    print("4. Scanning for available port...")
    try:
        port = find_free_port(5000)
        print(f"[OK] Found available port: {port}")
    except Exception as e:
        print(f"[FAIL] Port scan failed: {e}")
        sys.exit(1)

    # 5. Configure Nginx
    print("5. Scanning Nginx site configs...")
    nginx_conf_file = ""
    for root, dirs, files in os.walk("/etc/nginx"):
        for file in files:
            path = os.path.join(root, file)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    if SITE_DOMAIN in content:
                        nginx_conf_file = path
                        break
            except Exception:
                pass
        if nginx_conf_file:
            break

    if not nginx_conf_file:
        aapanel_path = f"/www/server/panel/vhost/nginx/{SITE_DOMAIN}.conf"
        if os.path.exists(aapanel_path):
            nginx_conf_file = aapanel_path

    if nginx_conf_file:
        print(f"[OK] Found Nginx config for {SITE_DOMAIN}: {nginx_conf_file}")
        if update_nginx_config(nginx_conf_file, port, SITE_DOMAIN):
            print("Testing and reloading Nginx...")
            os.system("nginx -t && systemctl reload nginx")
    else:
        print(f"[WARNING] Could not find Nginx config for {SITE_DOMAIN}. Please manually add /musicai/api/ reverse proxy to http://127.0.0.1:{port}/api/")

    # 6. Configure systemd service
    print("6. Creating/updating systemd service...")
    service_content = f"""[Unit]
Description=JCMusicAi Flask Backend
After=network.target

[Service]
User=root
WorkingDirectory={REMOTE_DIR}
ExecStart={python_executable} server.py
Restart=always
Environment=PYTHONUNBUFFERED=1
Environment=PORT={port}
Environment=DEBUG=False

[Install]
WantedBy=multi-user.target
"""
    try:
        with open("/etc/systemd/system/musicai.service", "w", encoding="utf-8") as f:
            f.write(service_content)
        print("[OK] systemd service file created/updated.")

        print("Restarting background service...")
        os.system("systemctl daemon-reload")
        os.system("systemctl enable musicai")
        os.system("systemctl restart musicai")
        print("[OK] Service reloaded and restarted.")

        print("Verifying service status...")
        os.system("systemctl status musicai --no-pager")

        # 7. Configure cron job for automatic cleanup
        print("\n7. Configuring automatic cleanup cron job (12-hour expiry)...")
        cron_content = f"""# Clean JCMusicAi temporary files older than 12 hours (720 minutes)
0 * * * * root find {REMOTE_DIR}/uploads/ -type f -mmin +720 -not -name ".*" -delete >/dev/null 2>&1
5 * * * * root find {REMOTE_DIR}/processed/ -type f -mmin +720 -not -name ".*" -delete >/dev/null 2>&1
"""
        try:
            with open("/etc/cron.d/musicai", "w", encoding="utf-8") as f:
                f.write(cron_content)
            os.chmod("/etc/cron.d/musicai", 0o644)
            print("[OK] Cleanup cron job configured at /etc/cron.d/musicai")
        except Exception as e:
            print(f"[WARNING] Failed to write cron job: {e}")

        print(f"\n8. Testing local loopback connection (port {port})...")
        import urllib.request
        import urllib.error

        loopback_ok = False
        for attempt in range(5):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
                    print(f"[OK] Local Flask connection successful, response code: {r.status}")
                    loopback_ok = True
                    break
            except Exception as e:
                print(f"Attempt {attempt + 1}/5 failed: {e}, retrying in 1.5s...")
                time.sleep(1.5)

        if not loopback_ok:
            print(f"[ERROR] Local loopback test failed.")
            print("Run 'sudo journalctl -u musicai -n 50 --no-pager' to check for errors.")
            sys.exit(1)

        print(f"\n[SUCCESS] JCMusicAi server setup complete!")
        print(f"Web access URL: https://{SITE_DOMAIN}/musicai")
    except Exception as e:
        print(f"[FAIL] Failed to register background service: {e}")

if __name__ == "__main__":
    main()
