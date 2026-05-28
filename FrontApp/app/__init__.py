from flask import Flask
import os


def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = 'your-secret-key'
    
    # 注册main蓝图(首页)
    from app.routes.main_routes import main_bp
    app.register_blueprint(main_bp)                      # 首页无前缀 访问路径 http://localhost:port/
    
    # 注册auth蓝图（登录）
    from app.routes.auth_routes import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/auth')  # 前缀 /auth，登录路径是 /auth/login
    
    return app