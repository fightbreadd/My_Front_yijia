from flask import Flask, render_template, jsonify, redirect, url_for, session, request
import bcrypt
import random
from datetime import datetime,timedelta


app = Flask(__name__)
app.secret_key = "your_secure_secret_key_here"  # 生产环境需替换为 os.urandom(24)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=False,
    SESSION_COOKIE_EXPIRES=None,
)

# 设置会话有效期为30秒
app.permanent_session_lifetime = timedelta(days=30)

AccInfo = {
    1: "UST",
    2: "LC" ,
    3: "苏劲",
    4: "wyy",
    5: "何晓凤",
    6: "测试",
}

# 用户信息（包含syslist配置）
Usr_Info = [
    {'admin':   {"passwd": "$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm", 'userid':1, 'permlev': 0, 'syslist': [1,2,3,4,5,6]}},
    {'wyf':     {"passwd": "$2a$10$0yu9Tz9X5c6k2.097LG3a.UzvrFO5aF2J2WaB0lQsBOHwCfCpWnxm", 'userid':2, 'permlev': 0, 'syslist': [1,2,3,4,5,6]}},
    {'zyb':     {"passwd": "$2a$10$kgwHWq07Dz2yf9CBfAl/VuRfW6ODusnpl05J1apwE//z.LSDlqO8C", 'userid':3, 'permlev': 0, 'syslist': [1,2,3,4,5,6]}},
    {'lwz':     {"passwd": "$2a$10$COCNVF93PR45PsfliptWYeNVDDYGsN1ICIqmZfttHO09UHqaOSpxK", 'userid':4, 'permlev': 0, 'syslist': [1,2,3,4,5,6]}},
    {'test':    {"passwd": "$2a$10$o/MvHU3hf/SHbUs7KF6gReogQAv6Shx19N8SRZv1vLZkU7klAbJ8C", 'userid':5, 'permlev': 1, 'syslist': []}},  # 空syslist，需要手动配置
    {'visitor': {"passwd": "$2a$10$meE7hiWLBGk0DNG/7E4Cr.Jgoxu9BS/whxKiAoWRGByosTrykWPD.", 'userid':6, 'permlev': 2, 'syslist': []}},  # 空syslist，需要手动配置
]

# 其他数据结构保持不变
OrdMsgInLine = {
    "000001" : {'name': '平安银行',
                'canceloff': False,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[188, 216]},
                    {'sysid': 3, 'usr': '苏劲', 'vol':[171, 562]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[324, 845]},
                ],
                'List50': [random.randint(1, 500) for _ in range(50)],
                'QxList': [random.randint(1, 500) for _ in range(200)],
              },
    "000063" : {'name': '中兴通讯', 
                'canceloff': False,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[8, 21]},
                    {'sysid': 2, 'usr': 'LC', 'vol':[121, 132]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[52, 865]},
                ],
                'List50': [random.randint(1, 500) for _ in range(50)],
                'QxList': [random.randint(1, 500) for _ in range(200)],
              },
    "300345" : {'name': '华民股份', 
                'canceloff': False,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[18, 521]},
                    {'sysid': 2, 'usr': 'LC', 'vol':[321, 132]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[352, 865]},
                ],
                'List50': [random.randint(1, 500) for _ in range(50)],
                'QxList': [random.randint(1, 500) for _ in range(200)],
              },
}

Hold = [
    {'sysid': 3, "usr": "苏劲",  "code": "300902", "codename": "国安达", 'sellable': 26100, 'curvol': 26100, 'value': 900000, 'cost': 10.59, 'profit': 610000.00, 'off': True},
    {'sysid': 3, "usr": "苏劲",  "code": "601788", "codename": "光大证券", 'sellable': 0, 'curvol': 12900, 'value': 255420, 'cost': 20.78, 'profit': -12614.91, 'off': False},
    {'sysid': 1, "usr": "UST",  "code": "002190", "codename": "成飞集成", 'sellable': 54000, 'curvol': 84000, 'value': 2020000, 'cost': 48.79, 'profit': -17.60, 'off': False},
    {'sysid': 1, "usr": "UST", 'code': '300649', 'codename': "杭州园林", 'sellable': 159300, 'curvol': 174600, 'value': 3268512, 'cost': 18.24, 'profit': 84506.39, 'off': False},
    {'sysid': 5, "usr": "何晓凤",  "code": "300902", "codename": "中油资本", 'sellable': 120900, 'curvol': 120900, 'value': 790000, 'cost': 4.58, 'profit': 890000.00, 'off': False},
    {'sysid': 6, "usr": "测试",  "code": "002685", "codename": "华东重机", 'sellable': 34400, 'curvol': 34400, 'value': 290000, 'cost': 8.62, 'profit': -18.15, 'off': False},
    {'sysid': 2, "usr": "LC",  "code": "600050", "codename": "中国联通", 'sellable': 73200, 'curvol': 73200, 'value': 465000, 'cost': 5.89, 'profit': 34404.52, 'off': False},
]

UsrAsset = [
    {'sysid': 1, "usr": "UST", "SZtotal": 1473, "SZava": 1065, "SHtotal": 0, "SHava": 0},
    {'sysid': 2, "usr": "LC", "SZtotal": 417, "SZava": 236, "SHtotal": 0, "SHava": 0},
    {'sysid': 3, "usr": "苏劲", "SZtotal": 1286, "SZava": 3, "SHtotal": 253, "SHava": 3},
    {'sysid': 4, "usr": "wyy", "SZtotal": 5, "SZava": 5, "SHtotal": 3, "SHava": 0},
    {'sysid': 5, "usr": "何晓凤", "SZtotal": 1744, "SZava": 0, "SHtotal": 2, "SHava": 2},
    {'sysid': 6, "usr": "测试", "SZtotal": 14, "SZava": 10, "SHtotal": 16, "SHava": 16},
]

BuyOrdinList = [
    {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已报", "price": 11.84, "local_id": '100012'},
    {'sysid': 2, "usr": "LC", "code": "600000", "codename": "浦发银行", "vol": 2000, 'tradevol': 0, 'notradevol': 2000, "state": "已报", "price": 12.56, "local_id": '100016'},
    {'sysid': 3, "usr": "苏劲", "code": "000001", "codename": "平安银行", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已报", "price": 11.84, "local_id": '100018'},
    {'sysid': 5, "usr": "何晓凤", "code": "600000", "codename": "浦发银行", "vol": 6000, 'tradevol': 2000, 'notradevol': 4000, "state": "部分成交", "price": 12.56, "local_id": '100026'},
]

BuyOrdnotCancel = [
    {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 1000, "tradevol": 1000, 'notradevol': 0, 'state': "全部成交", "price": 12.56, "local_id": '100012'},
    {'sysid': 2, "usr": "LC", "code": "300542", "codename": "新晨科技", "vol": 2000, 'tradevol': 1200, 'notradevol': 800, 'state': "部成部撤", "price": 26.30, "local_id": '100018'},
    {'sysid': 3, "usr": "苏劲", "code": "688788", "codename": "科思科技", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已撤", "price": 73.98, "local_id": '100128'},
    {'sysid': 5, "usr": "何晓凤", "code": "002953", "codename": "日丰股份", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已拒绝", "price": 12.61, "local_id": '1000252'},
]

SellOrdinList = []
SellOrdnotCancel = []

MsgList = [
    {"time": "2024-05-20 09:30:12", "content": "平安银行（000001）委托单已报", "type": "info"},
    {"time": "2024-05-20 09:35:45", "content": "中国联通（600050）部分成交", "type": "success"},
    {"time": "2024-05-20 10:10:23", "content": "科思科技（688788）委托单已撤", "type": "warning"},
    {"time": "2024-05-20 11:20:56", "content": "日丰股份（002953）委托单已拒绝", "type": "danger"},
]


# 辅助函数：获取当前用户的信息
def get_current_user_info():
    """获取当前登录用户在Usr_Info中的详细信息"""
    if 'username' not in session:
        return None
    username = session['username']
    for user_dict in Usr_Info:
        if username in user_dict:
            return user_dict[username]
    return None


# 配置相关接口
@app.route('/api/get_configurable_users')
def get_configurable_users():
    """获取可配置的账户列表"""
    current_user = get_current_user_info()
    if not current_user:
        return jsonify({"status": "error", "msg": "未登录"}), 401
    
    # 根据用户权限过滤可配置的账户（示例逻辑，可根据实际需求调整）
    configurable_users = []
    for user_dict in Usr_Info:
        for username, data in user_dict.items():
            # 权限为0的用户可以配置所有账户，其他权限可能有限制
            if current_user['permlev'] == 0 or data['permlev'] >= current_user['permlev']:
                configurable_users.append({
                    "username": username,
                    "userid": data["userid"],
                    "permlev": data["permlev"],
                    "display_name": next((k for k, v in AccInfo.items() if v == data["userid"]), username)
                })
    return jsonify({"status": "success", "data": configurable_users})


@app.route('/api/save_config', methods=['POST'])
def save_config():
    """保存账户配置到用户的syslist"""
    current_user = get_current_user_info()
    if not current_user:
        return jsonify({"status": "error", "msg": "未登录"}), 401
    
    data = request.get_json()
    selected_sysids = data.get('selected_sysids', [])
    # 验证选中的sysid是否有效
    valid_sysids = [data["userid"] for user_dict in Usr_Info for data in user_dict.values()]
    filtered_sysids = [sid for sid in selected_sysids if sid in valid_sysids]
    
    # 更新当前用户的syslist
    current_user['syslist'] = filtered_sysids
    return jsonify({"status": "success", "msg": "配置保存成功", "data": filtered_sysids})


# 数据过滤工具函数
def filter_data_by_config(data_list, config_sysids):
    """根据配置的sysids过滤数据"""
    if not config_sysids:
        return []
    return [item for item in data_list if item.get('sysid') in config_sysids]


def filter_ord_msg(ord_msg_dict, config_sysids):
    """过滤订单消息数据"""
    if not config_sysids:
        return {}
    
    filtered_ord_msg = {}
    for code, data in ord_msg_dict.items():
        # 只保留包含配置用户的订单消息
        has_config_user = any(usr["sysid"] in config_sysids for usr in data["UsrList"])
        if has_config_user:
            filtered_ord_msg[code] = data
    return filtered_ord_msg


# 登录路由
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        error_msg = session.pop('error_msg', None)
        return render_template('login.html', error_msg=error_msg)
    
    username = request.form.get('username').strip()
    password = request.form.get('password').strip()
    error_msg = ""
    
    user_data = None
    for user_dict in Usr_Info:
        if username in user_dict:
            user_data = user_dict[username]
            break
    
    if not user_data:
        error_msg = "用户不存在"
    else:
        input_pwd_bytes = password.encode('utf-8')
        stored_pwd_bytes = user_data['passwd'].encode('utf-8')
        if not bcrypt.checkpw(input_pwd_bytes, stored_pwd_bytes):
            error_msg = "密码错误"
        else:
            # 登录成功，保存用户信息到会话
            session['username'] = username
            session['userid'] = user_data['userid']
            session['permlev'] = user_data['permlev']
            return redirect(url_for('index'))
    
    session['error_msg'] = error_msg
    return redirect(url_for('login'))


@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    # 获取当前用户的配置（从syslist读取）
    current_user = get_current_user_info()
    config_sysids = current_user.get('syslist', []) if current_user else []
    
    # 处理消息列表（过滤无效时间格式）
    safe_msg_list = []
    for msg in MsgList:
        try:
            datetime.strptime(msg['time'], "%Y-%m-%d %H:%M:%S")
            safe_msg_list.append(msg)
        except (ValueError, TypeError):
            continue
    
    # 根据配置过滤数据
    filtered_ord_msg = filter_ord_msg(OrdMsgInLine, config_sysids)
    filtered_hold = filter_data_by_config(Hold, config_sysids)
    filtered_usr_asset = filter_data_by_config(UsrAsset, config_sysids)
    filtered_buy_ordin = filter_data_by_config(BuyOrdinList + BuyOrdnotCancel, config_sysids)
    filtered_sell_ordin = filter_data_by_config(SellOrdinList + SellOrdnotCancel, config_sysids)
    
    return render_template(
        'index_terminal.html',
        username=session['username'],
        userid=session['userid'],
        permlev=session['permlev'],
        
        ord_msg_inline  = filtered_ord_msg,
        trade_hold_data = filtered_hold,
        usr_asset       = filtered_usr_asset,
        buy_ordin       = filtered_buy_ordin,
        sell_ordin      = filtered_sell_ordin,
        msg_list        = safe_msg_list,
        isconfig        = len(config_sysids) > 0  # 根据syslist是否为空判断是否已配置
    )


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/test_trading', methods=['POST'])
def trading():
    if 'username' not in session:
        return jsonify({"status": "error", "msg": "用户未登录"}), 401
    
    data = request.get_json()
    msg = data.get('msg', '')
    userid = session['userid']
    
    return jsonify({
        "status": "success",
        "received_msg": msg,
        "userid": userid,
        "msg": "交易接口已接收请求（待实现业务逻辑）"
    })


if __name__ == '__main__':
    app.run(debug=True)
    