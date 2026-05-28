@echo off
chcp 65001 >nul
title TestHub Platform 一键关闭

echo ========================================
echo   TestHub Platform 一键关闭
echo ========================================
echo.

:: === 关闭 Django (端口 8000) ===
echo [1/3] 关闭 Django 后端...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000.*LISTENING"') do (
    taskkill /pid %%a /f 2>nul && echo [√] Django 已关闭 (PID: %%a)
)
:: 也尝试按窗口标题关闭
taskkill /fi "WINDOWTITLE eq Django Backend" /f 2>nul

:: === 关闭 Vue (端口 5173) ===
echo [2/3] 关闭 Vue 前端...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173.*LISTENING"') do (
    taskkill /pid %%a /f 2>nul && echo [√] Vue 已关闭 (PID: %%a)
)
taskkill /fi "WINDOWTITLE eq Vue Frontend" /f 2>nul

:: === 关闭 MySQL ===
echo [3/3] 关闭 MySQL...
net stop mysql 2>nul
if %errorlevel% neq 0 (
    echo [!] MySQL 服务未注册，请通过 XAMPP 面板关闭
) else (
    echo [√] MySQL 已关闭
)

echo.
echo ========================================
echo   已全部关闭
echo ========================================
pause
