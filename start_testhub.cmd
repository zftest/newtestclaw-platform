@echo off
chcp 65001 >nul
title TestHub - 启动中...

echo ╔════════════════════════════════════════════╗
echo ║     TestHub 智能测试平台 - 一键启动         ║
echo ╚════════════════════════════════════════════╝
echo.

:: ============================================
::  1. 启动 Redis
:: ============================================
echo [1/3] 启动 Redis 缓存服务...
start "TestHub-Redis" /MIN D:\trace-pros\redis-bin\redis-server.exe D:\trace-pros\redis-bin\redis.windows.conf
timeout /t 3 /nobreak >nul
echo        Redis 已启动 ^(端口 6379^)

:: ============================================
::  2. 启动 Django 后端
:: ============================================
echo [2/3] 启动 Django 后端服务...

:: 关键修复：直接用 venv 里的 python.exe 绝对路径，不依赖 activate.bat
: 添加 ADB 到 PATH（供 AppTestConfig 默认 'adb' 使用 + 平台截图等功能）
start "TestHub-Django" /D "D:\trace-pros\testhub_platform-main" cmd /k "set PATH=%%PATH%%;D:\trace-pros\platform-tools && D:\trace-pros\testhub_platform-main\venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000"

:: 等待 Django 启动（最多 30 秒，15 次重试）
echo        等待 Django 启动...
set /a DJANGO_RETRY=0
:wait_django
timeout /t 2 /nobreak >nul
set /a DJANGO_RETRY+=1
netstat -ano | findstr " 0.0.0.0:8000 " | findstr LISTENING >nul 2>&1
if %errorlevel% equ 0 goto django_ok
if %DJANGO_RETRY% lss 15 goto wait_django
echo.
echo ⚠️  警告：Django 启动超时！请检查 Django 窗口是否有报错。
echo       可以手动启动排查：D:\trace-pros\testhub_platform-main\venv\Scripts\python.exe manage.py runserver
echo.
pause
exit /b 1
:django_ok
echo        Django 后端已启动 ^(端口 8000^)

:: ============================================
::  3. 启动 Vue 前端
:: ============================================
echo [3/3] 启动 Vue 前端服务...
start "TestHub-Frontend" /D "D:\trace-pros\testhub_platform-main\frontend" cmd /k "npm run dev"

:: 等待前端编译（最多 60 秒，20 次重试）
echo        等待前端编译...
set /a VUE_RETRY=0
:wait_vue
timeout /t 3 /nobreak >nul
set /a VUE_RETRY+=1
netstat -ano | findstr " 127.0.0.1:3000 " | findstr LISTENING >nul 2>&1
if %errorlevel% equ 0 goto vue_ok
netstat -ano | findstr " 0.0.0.0:3000 " | findstr LISTENING >nul 2>&1
if %errorlevel% equ 0 goto vue_ok
if %VUE_RETRY% lss 20 goto wait_vue
echo.
echo ⚠️  警告：前端启动超时！请检查 Vue 窗口是否有报错。
echo.
pause
exit /b 1
:vue_ok
echo        Vue 前端已启动 ^(端口 3000^)

:: ============================================
::  启动结果
:: ============================================
echo.
echo ╔════════════════════════════════════════════╗
echo ║           全部服务启动完成！                ║
echo ╠════════════════════════════════════════════╣
echo ║  前端页面 : http://127.0.0.1:3000          ║
echo ║  后端 API  : http://127.0.0.1:8000          ║
echo ║  接口文档 : http://127.0.0.1:8000/api/docs/ ║
echo ║  管理后台 : http://127.0.0.1:8000/admin/    ║
echo ╠════════════════════════════════════════════╣
echo ║  管理员   : admin / admin123456             ║
echo ╚════════════════════════════════════════════╝
echo.
echo 按任意键关闭此窗口（不影响服务运行）...
pause >nul
