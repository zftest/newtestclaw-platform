-- ============================================================
-- MySQL 初始化脚本 - Docker 启动时自动执行
-- ============================================================

-- 确保字符集正确
ALTER DATABASE testhub CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 设置全局变量
SET GLOBAL character_set_server = utf8mb4;
SET GLOBAL collation_server = utf8mb4_unicode_ci;
SET GLOBAL max_allowed_packet = 67108864;
