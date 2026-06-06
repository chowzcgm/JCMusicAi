@echo off
title Amsun AI 歌曲过审与音质优化工具 v3.0.0
echo ========================================================
echo        Amsun AI 歌曲过审与音质优化工具 v3.0.0
echo ========================================================
echo.
echo [*] 正在检查 Python 依赖包是否安装...
python -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [警告] 依赖包安装失败，但我们将尝试继续启动服务...
) else (
    echo [OK] 依赖包检查完成。
)
echo.
echo [*] 正在启动本地 Flask Web 接口服务 (端口: 5000)...
echo.
echo [提示] 局域网访问方法：
echo 1. 本机浏览器访问: http://localhost:5000 或 http://127.0.0.1:5000
echo 2. 同局域网内其他设备访问，请使用本机的局域网 IP:
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr "IPv4"') do (
    echo    - http:%%a:5000
)
echo.
echo [*] 启动成功后，会自动在默认浏览器打开本机页面。
echo 按 Ctrl+C 可以随时退出服务。
echo --------------------------------------------------------
start "" http://localhost:5000
python server.py
pause
