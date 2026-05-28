from flask import Blueprint, render_template, request, redirect, url_for

# 创建蓝图，名称为auth_bp，模板目录指向auth子文件夹
auth_bp = Blueprint('auth', __name__, template_folder='templates/auth')

# 登录路由（访问路径：/auth/login）
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        # 处理登录逻辑（省略）
        return redirect(url_for('user.profile'))  # 跳转到user蓝图的profile路由
    # 渲染auth目录下的login.html
    return render_template('login.html')

# 注册路由（访问路径：/auth/register）
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        # 处理注册逻辑（省略）
        return redirect(url_for('auth.login'))
    return render_template('register.html')