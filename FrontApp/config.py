import os

# 密钥（实际项目使用环境变量）
SECRET_KEY = os.getenv('SECRET_KEY', 'dev_secret_key_123456')

# 会话配置（优化性能）
SESSION_TYPE = 'filesystem'
SESSION_FILE_DIR = './.flask_session'
SESSION_PERMANENT = False
SESSION_USE_SIGNER = True
PERMANENT_SESSION_LIFETIME = 3600  # 会话有效期1小时

# 性能优化配置
JSON_AS_ASCII = False
JSON_SORT_KEYS = False
SEND_FILE_MAX_AGE_DEFAULT = 3600  # 静态文件缓存

# 自动刷新间隔（前端使用）
AUTO_REFRESH_INTERVAL = 5000  # 5秒（可根据需求调整）