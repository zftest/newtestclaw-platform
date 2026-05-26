"""创建超级管理员（如已存在则跳过）"""
import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

import django
django.setup()

from django.contrib.auth import get_user_model
User = get_user_model()

username = 'admin'
email = 'admin@testhub.local'
password = 'admin123456'

if User.objects.filter(username=username).exists():
    print(f'[跳过] 管理员 {username} 已存在')
else:
    User.objects.create_superuser(
        username=username,
        email=email,
        password=password
    )
    print(f'[成功] 管理员已创建: {username} / {password}')
