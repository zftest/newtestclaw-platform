#!/bin/bash
# ============================================================
# TestHub Docker 入口脚本
# 1. 等待 MySQL 就绪
# 2. 执行 Django 迁移
# 3. 收集静态文件
# 4. 创建默认超级用户
# 5. 启动 Supervisor（Daphne + Nginx）
# ============================================================

set -e

echo "============================================"
echo "  TestHub 智能测试管理平台 - Docker 启动中..."
echo "============================================"

# ---- 等待 MySQL 就绪 ----
echo ">>> 等待 MySQL 数据库就绪..."
MAX_RETRIES=30
RETRY_COUNT=0
while [ $RETRY_COUNT -lt $MAX_RETRIES ]; do
    if python3 -c "
import pymysql
try:
    conn = pymysql.connect(
        host='${DB_HOST:-db}',
        port=int('${DB_PORT:-3306}'),
        user='${DB_USER:-root}',
        password='${DB_PASSWORD}',
        database='${DB_NAME:-testhub}',
        charset='utf8mb4'
    )
    conn.close()
    print('OK')
except Exception as e:
    exit(1)
" 2>/dev/null; then
        echo ">>> MySQL 数据库连接成功！"
        break
    fi
    RETRY_COUNT=$((RETRY_COUNT + 1))
    echo ">>> 等待 MySQL... (${RETRY_COUNT}/${MAX_RETRIES})"
    sleep 3
done

if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
    echo "!!! MySQL 连接超时，但继续尝试启动..."
fi

# ---- Django 初始化 ----
echo ">>> 执行 Django 数据库迁移..."
python3 manage.py migrate --noinput

echo ">>> 收集静态文件..."
python3 manage.py collectstatic --noinput 2>/dev/null || echo ">>> 静态文件收集跳过（可能已是最新）"

# ---- 创建默认超级用户（如果不存在） ----
echo ">>> 检查默认管理员账户..."
python3 manage.py shell -c "
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser('admin', 'admin@testhub.local', 'admin123456')
    print('>>> 默认管理员已创建: admin / admin123456')
else:
    print('>>> 管理员账户已存在，跳过创建')
" 2>/dev/null || echo ">>> 管理员创建跳过（用户表可能已存在）"

# ---- 显示启动信息 ----
echo ""
echo "============================================"
echo "  TestHub 启动成功！"
echo "  - 前端页面:    http://localhost"
echo "  - 后端 API:    http://localhost:8000/api/docs/"
echo "  - Django Admin: http://localhost/admin/"
echo "  - 默认管理员:   admin / admin123456"
echo "============================================"
echo ""

# ---- 启动 Supervisor ----
exec /usr/bin/supervisord -n -c /etc/supervisor/supervisord.conf
