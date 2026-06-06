import os
import sys

# Production MySQL Database Config
PROD_DB_CONFIG = """# Production MySQL Database Config
DB_HOST = '127.0.0.1'
DB_USER = 'jcmusicaisql'
DB_PASSWORD = 'Jcmusicaisql'
DB_NAME = 'jcmusicaisql'
"""

def main():
    print("=== 惟泽音乐 (JCAI) 生产服务器环境自动配置开始 ===")
    
    # Check root privileges
    if os.geteuid() != 0:
        print("[FAIL] 请使用 root 权限运行此脚本 (例如: sudo python3 setup_server.py)")
        sys.exit(1)
        
    REMOTE_DIR = "/usr/share/nginx/html/musicai"
    
    # 1. Write production db_config.py
    print("1. 写入生产环境数据库配置...")
    try:
        with open(os.path.join(REMOTE_DIR, "db_config.py"), "w", encoding="utf-8") as f:
            f.write(PROD_DB_CONFIG)
        print("[OK] db_config.py 已成功写入。")
    except Exception as e:
        print(f"[FAIL] 写入 db_config.py 失败: {e}")
        sys.exit(1)
        
    # 2. Install FFmpeg and Pip
    print("2. 正在检测并安装系统依赖 (ffmpeg, pip)...")
    if os.path.exists("/usr/bin/apt-get") or os.path.exists("/usr/sbin/apt-get"):
        os.system("apt-get update -y")
        os.system("apt-get install -y python3-pip ffmpeg")
    elif os.path.exists("/usr/bin/yum") or os.path.exists("/usr/sbin/yum"):
        os.system("yum install -y epel-release")
        os.system("yum install -y python3-pip ffmpeg")
    else:
        print("[WARNING] 未能识别的包管理器，请手动确保安装了 ffmpeg 和 pip3")
        
    # 3. Install Python requirements
    print("3. 安装 Python 库依赖...")
    os.system("python3 -m pip install --upgrade pip")
    os.system(f"python3 -m pip install -r {os.path.join(REMOTE_DIR, 'requirements.txt')}")
    print("[OK] Python 依赖安装完成。")
    
    # 4. Modify Nginx configuration
    print("4. 正在自动扫描 Nginx 站点配置...")
    nginx_conf_file = ""
    for root, dirs, files in os.walk("/etc/nginx"):
        for file in files:
            path = os.path.join(root, file)
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    if "www.busou.net" in content:
                        nginx_conf_file = path
                        break
            except Exception:
                pass
        if nginx_conf_file:
            break
            
    if not nginx_conf_file:
        # Check aaPanel standard path
        aapanel_path = "/www/server/panel/vhost/nginx/www.busou.net.conf"
        if os.path.exists(aapanel_path):
            nginx_conf_file = aapanel_path

    if nginx_conf_file:
        print(f"[OK] 找到 www.busou.net 的 Nginx 配置文件: {nginx_conf_file}")
        with open(nginx_conf_file, "r", encoding="utf-8", errors="ignore") as f:
            nginx_content = f.read()
            
        if "/musicai/api/" in nginx_content:
            print("[INFO] Nginx 代理配置已存在，跳过注入。")
        else:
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
            lines = nginx_content.split("\n")
            injected = False
            for idx, line in enumerate(lines):
                if "server_name" in line and "busou.net" in line:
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
                with open(nginx_conf_file, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))
                print("[OK] Nginx 配置隔离代理写入成功。")
                print("正在测试并重载 Nginx...")
                os.system("nginx -t && systemctl reload nginx")
            else:
                print("[ERROR] 无法在 Nginx 配置文件中定位插入点，请手动添加 proxy 代理。")
    else:
        print("[WARNING] 未找到包含 www.busou.net 的 Nginx 配置文件，请手动为网站添加 /musicai/api/ 反向代理到 http://127.0.0.1:5000/api/")
        
    # 5. Configure Systemd Daemon Service
    print("5. 正在创建 systemd 后台服务守护进程...")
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
    try:
        with open("/etc/systemd/system/musicai.service", "w", encoding="utf-8") as f:
            f.write(service_content)
        print("[OK] systemd 服务文件已创建。")
        
        print("正在启用并启动后台服务...")
        os.system("systemctl daemon-reload")
        os.system("systemctl enable musicai")
        os.system("systemctl restart musicai")
        print("[OK] 服务已启动。")
        
        # Check status
        print("正在验证服务状态...")
        os.system("systemctl status musicai --no-pager")
        print("\n[SUCCESS] 惟泽音乐 (JCAI) 服务器部署与配置圆满成功！")
        print("WEB 访问地址：https://www.busou.net/musicai")
    except Exception as e:
        print(f"[FAIL] 注册后台服务失败: {e}")

if __name__ == "__main__":
    main()
