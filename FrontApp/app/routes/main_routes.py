from flask import Blueprint, render_template

main_bp = Blueprint('main', __name__)

# 首页路由(端点名为 main.index，对应 url_for('main.index'))
@main_bp.route('/')
def index():
    return render_template('base.html')  # 需在 templates 下新建 base.html