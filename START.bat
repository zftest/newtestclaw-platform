@echo off
chcp 65001 >nul
title TestHub Platform 一键启动

echo ========================================
echo   TestHub Platform 一键启动
echo ========================================
echo.

:: === MySQL (XAMPP MariaDB) ===
echo [1/3] 启动 MySQL...
net start mysql 2>nul
if %errorlevel% neq 0 (
    echo [!] MySQL 服务未注册为 Windows 服务，请手动启动 XAMPP
) else (
    echo [√] MySQL 已启动
)

:: === Django 后端 ===
echo [2/3] 启动 Django 后端 (端口 8000)...
cd /d D:\trace-pros\testhub_platform-main
start "Django Backend" cmd /c "venv\Scripts\activate && python manage.py runserver 0.0.0.0:8000"
echo [√] Django 后端已启动

:: === Vue 前端 ===
echo [3/3] 启动 Vue 前端 (端口 5173)...
cd /d D:\trace-pros\testhub_platform-main\frontend
start "Vue Frontend" cmd /c "npm run dev"
echo [√] Vue 前端已启动

echo.
echo ========================================
echo   启动完成！
echo   前端: http://localhost:5173
echo   后端: http://localhost:8000
echo ========================================
pause
