@echo off
chcp 65001 >nul
title TestHub - 关闭中...

echo ╔════════════════════════════════════════════╗
echo ║     TestHub 智能测试平台 - 一键关闭         ║
echo ╚════════════════════════════════════════════╝
echo.

:: ============================================
::  1. 关闭 Vue 前端（端口 3000）
:: ============================================
echo [1/4] 关闭 Vue 前端 ^(端口 3000^)...
set FOUND=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":3000 " ^| findstr LISTENING 2^>nul') do (
    taskkill /F /PID %%a >nul 2>&1
    echo        PID %%a 已终止
    set FOUND=1
)
if %FOUND% equ 0 echo        无需关闭

:: ============================================
::  2. 关闭 Django 后端（端口 8000）
:: ============================================
echo [2/4] 关闭 Django 后端 ^(端口 8000^)...
set FOUND=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr LISTENING 2^>nul') do (
    taskkill /F /PID %%a >nul 2>&1
    echo        PID %%a 已终止
    set FOUND=1
)
if %FOUND% equ 0 echo        无需关闭

:: ============================================
::  3. 关闭 Redis（端口 6379）
:: ============================================
echo [3/4] 关闭 Redis 缓存 ^(端口 6379^)...
set FOUND=0
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":6379 " ^| findstr LISTENING 2^>nul') do (
    taskkill /F /PID %%a >nul 2>&1
    echo        PID %%a 已终止
    set FOUND=1
)
if %FOUND% equ 0 echo        无需关闭

:: ============================================
::  4. 关闭各服务窗口（清理残留子进程）
:: ============================================
echo [4/4] 关闭服务窗口...
taskkill /FI "WINDOWTITLE eq TestHub-Django" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq TestHub-Frontend" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq TestHub-Redis" /F >nul 2>&1
echo        已清理

echo.
echo ╔════════════════════════════════════════════╗
echo ║           所有服务已关闭！                  ║
echo ╚════════════════════════════════════════════╝
echo.
echo 按任意键关闭此窗口...
pause >nul
