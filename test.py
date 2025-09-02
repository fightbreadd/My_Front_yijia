from pymongo import MongoClient
import configparser
from datetime import datetime
import timeit
import time
import bcrypt


# 登陆MongoDB
def MongoLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)

    # 登录行情数据库
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    user = conf.get(sec, "user")
    pwd = conf.get(sec, "pwd")
    if user and pwd:
        uri = 'mongodb://{}:{}@{}:{}'.format(user, pwd, server, port)
    else:
        uri = 'mongodb://{}:{}/'.format(server, port)
    print(uri)
    client  = MongoClient(uri)

    return client


def GetUsrOrd(client, basename, tablename):
    table  = client.get_database(basename).get_collection(tablename) 
    TestSymbolList = ['000001', '600000']
    data_list = []
    # 方向为买入
    for data in table.find({"side": 1}):
        # 剔除测试订单
        if data['code'] in TestSymbolList:
            continue
        # 剔除acc_no不正确的订单
        if len(data['account_no']) <= 0:
            continue
        OrdTime = data['order_time'].strftime('%H%M%S')
        # 获取exec_id
        if 'exec_id' in data.keys():
            exec_id = data['exec_id']
        else:
            exec_id = -1
        if 'cancel_exec_id' in data.keys():
            clx_exec_id = data['cancel_exec_id']
        else:
            clx_exec_id = -1
        data_list.append({'code': data['code'], 'account_no': data['account_no'], 'exec_id': exec_id, 'clx_exec_id': clx_exec_id,
                          'state': data['order_state'], 'order_time': int(OrdTime), 'local_id': data['order_id'], 'vol': data['vol']})
        
    for item in data_list:
        if item['code'] == '001287' and item['account_no'] == '02709900326501':
            print(item)



 

def NanoToHHMMSS(nanoseconds):
    s = nanoseconds // 1_000_000_000
    h, r = divmod(s, 3600)
    h = h % 24 + 8
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def date_Meth(nanoseconds):
    seconds = nanoseconds / 1e9
    local_time_tuple = time.localtime(seconds)
    return time.strftime('%H:%M:%S', local_time_tuple)


def check_passwd(user_password):
    # 假设这是从数据库中获取的哈希值
    stored_hash = b'$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm' 
    
    
    # 将用户输入的密码转换为字节串，并与存储的哈希值进行比较
    user_password_bytes = user_password.encode('utf-8')
    
    # 使用bcrypt.checkpw()来验证密码
    if bcrypt.checkpw(user_password_bytes, stored_hash):
        print("密码匹配")
    else:
        print("密码不匹配")


def main():
    # 配置MongoDB连接
    # _config = './config.ini'
    # sec_17 = 'mongo-17'
    # ClientLocal = MongoLogin(_config, sec_17)

    # print(NanoToHHMMSS(1753755521647076947))
    # print(date_Meth(1753755521647076947))

    # use_time = timeit.timeit(lambda: NanoToHHMMSS(1753755521647076947), number=1_000_000)
    # met_time = timeit.timeit(lambda: date_Meth(1753755521647076947), number=1_000_000)

    # print("usetime = {} {}".format(use_time, met_time))

    check_passwd('123456')


if __name__ == '__main__':
    main()


AccInfo = {
    1: "UST",
    2: "LC" ,
    3: "苏劲",
    4: "wyy",
    5: "何晓凤",
    6: "测试",
}

Usr_Info = {
    'admin':   {"passwd": "$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm", 'userid':1, 'permlev': 0, 'syslist': [1,2,3,4,5,6]},
    'wyf':     {"passwd": "$2a$10$0yu9Tz9X5c6k2.097LG3a.UzvrFO5aF2J2WaB0lQsBOHwCfCpWnxm", 'userid':2, 'permlev': 0, 'syslist': [1,2,3,4,5,6]},
    'zyb':     {"passwd": "$2a$10$kgwHWq07Dz2yf9CBfAl/VuRfW6ODusnpl05J1apwE//z.LSDlqO8C", 'userid':3, 'permlev': 0, 'syslist': [1,2,3,4,5,6]},
    'lwz':     {"passwd": "$2a$10$COCNVF93PR45PsfliptWYeNVDDYGsN1ICIqmZfttHO09UHqaOSpxK", 'userid':4, 'permlev': 0, 'syslist': [1,2,3,4,5,6]},
    'test':    {"passwd": "$2a$10$o/MvHU3hf/SHbUs7KF6gReogQAv6Shx19N8SRZv1vLZkU7klAbJ8C", 'userid':5, 'permlev': 1, 'syslist': []},  # 空syslist，需要手动配置
    'visitor': {"passwd": "$2a$10$meE7hiWLBGk0DNG/7E4Cr.Jgoxu9BS/whxKiAoWRGByosTrykWPD.", 'userid':6, 'permlev': 2, 'syslist': []},  # 空syslist，需要手动配置
}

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

TradeHold = [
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
    {"time": "20240520 09:30:12", "content": "平安银行(000001)委托单已报", "type": "info", "syslist":[1,2,3,5]},
    {"time": "20240520 09:35:45", "content": "中国联通(600050)部分成交", "type": "success", "syslist":[2,3,6]},
    {"time": "20240520 10:10:23", "content": "科思科技(688788)委托单已撤", "type": "warning", "syslist":[1,3,5]},
    {"time": "20240520 11:20:56", "content": "日丰股份(002953)委托单已拒绝", "type": "error", "syslist":[1,2,4,6]},
]

def update_ordmsginline():
    return OrdMsgInLine

def update_tradehold():
    return TradeHold

def update_usrasset():
    return UsrAsset

def update_ordlist():
    return BuyOrdinList, BuyOrdnotCancel, SellOrdinList, SellOrdnotCancel

def update_msglist():
    return MsgList

# ---------------------- 2. 主界面路由 ----------------------
@app.route('/')
@login_required_with_activity  # 验证登录+更新活动时间
def index():
    # 1. 获取当前用户完整信息
    current_username = session['username']
    current_user = Usr_Info[current_username]  # 从用户字典中获取当前用户数据
    user_syslist = current_user.get('syslist', [])  # 读取当前用户的syslist
    IsConfig = 1 if len(user_syslist) > 0 else 0    # 1=已配置，0=未配置

    # 2. 过滤所有数据（仅保留当前用户有权限的记录）
    # - 撤单界面数据：OrdMsgInLine（需包含用户sysid的UsrList）
    ord_msg_inline_data = {}
    for code, ord_info in update_ordmsginline().items():
        # 检查该股票是否有用户有权限的Usr记录
        has_perm = any(usr_item['sysid'] in user_syslist for usr_item in ord_info['UsrList'])
        if has_perm:
            # 提取当前用户有权限的vol值（用于后续高亮）
            vol_set = set()
            for usr_item in ord_info['UsrList']:
                if usr_item['sysid'] in user_syslist:
                    vol_set.update(usr_item['vol'])
            ord_msg_inline_data[code] = {**ord_info, 'vol_set': vol_set}  # 新增vol_set用于高亮

    # - 持仓数据：TradeHold（按sysid过滤）
    trade_hold_data = [item for item in update_tradehold() if item['sysid'] in user_syslist]
    
    # - 用户信息数据：UsrAsset（按sysid过滤）
    usr_asset_data = [item for item in update_usrasset() if item['sysid'] in user_syslist]
    
    # - 买委托数据：BuyOrdinList + BuyOrdnotCancel（按sysid过滤）
    buy_ordin_all = update_ordlist()[0] + update_ordlist()[1]
    buy_ordin_data = [item for item in buy_ordin_all if item['sysid'] in user_syslist]
    
    # - 卖委托数据：SellOrdinList + SellOrdnotCancel（按sysid过滤）
    sell_ordin_all = update_ordlist()[2] + update_ordlist()[3]
    sell_ordin_data = [item for item in sell_ordin_all if item['sysid'] in user_syslist]
    
    # - 消息列表：MsgList（syslist与用户syslist有交集）
    msg_list_data = [
        item for item in update_msglist() 
        if any(sysid in user_syslist for sysid in item['syslist'])
    ]

    return render_template('index_layout.html',
                           usr_info     = Usr_Info,
                           acc_info     = AccInfo,
                           username     = session['username'],
                           userid       = session['userid'],
                           permlev      = session['permlev'],          # 登录校验部分
                           
                           syslist      = user_syslist,                # 传递当前用户的账户列表
                           isconfig     = IsConfig,                    # 传递配置状态（用于前端提示）

                           # 新增过滤后的数据
                           ord_msg_inline_data = ord_msg_inline_data,  # 撤单界面数据
                           trade_hold_data     = trade_hold_data,      # 持仓数据
                           usr_asset_data      = usr_asset_data,       # 用户信息数据
                           buy_ordin_data      = buy_ordin_data,       # 买委托数据
                           sell_ordin_data     = sell_ordin_data,      # 卖委托数据
                           msg_list_data       = msg_list_data,        # 消息列表数据

<!-- 交易终端内容（权限控制） -->
            {% if permlev < 2 %}
            <div id="trading-terminal" class="tab-content hidden animate-fade h-full">
                {% if isconfig == 0 %}
                <!-- 未配置账户时显示提示 -->
                <div class="flex items-center justify-center h-full p-4 bg-gray-50 border border-gray-200 rounded-lg">
                    <div class="text-center">
                        <i class="fa fa-exclamation-circle text-yellow-500 text-4xl mb-4"></i>
                        <p class="text-lg text-gray-700">请优先配置用户</p>
                        <button id="prompt-config-btn" class="mt-4 px-4 py-2 bg-primary text-white rounded hover:bg-primary/90 transition-colors">
                            配置用户
                        </button>
                    </div>
                </div>
                {% else %}
                <!-- 已配置账户 - 使用flex占满空间 -->
                <div class="h-full flex flex-col">
                    <!-- 内容区域占满剩余高度 -->
                    <div class="flex h-full gap-3 p-2">
                        <!-- 左侧区域 65% -->
                        <div class="w-[65%] h-full bg-gray-50 border border-gray-200 rounded-lg p-3 flex items-center justify-center">
                            <p class="text-gray-400">左侧区域 </p>
                        </div>
                        <!-- 右侧区域 35% - 分为上下两部分，比例7:3 -->
                        <div class="w-[35%] bg-gray-50 border border-gray-200 rounded-lg p-0 flex flex-col">
                            <!-- 右侧上部分 70% -->
                            <div class="h-[70%] p-3 flex items-center justify-center border-b border-gray-200">
                                <p class="text-gray-400">右侧上区域 </p>
                            </div>
                            <!-- 右侧下部分 30% -->
                            <div class="h-[30%] p-3 flex items-center justify-center">
                                <p class="text-gray-400">右侧下区域 </p>
                            </div>
                        </div>
                    </div>
                </div>
                {% endif %}
            </div>
            {% endif %}

    // 选项卡切换功能
        const tabContainers = document.querySelectorAll('.tab');
        tabContainers.forEach(container => {
            const buttons = container.querySelectorAll('button');
            const tabGroup = container.getAttribute('data-tab-group');
            
            buttons.forEach(button => {
                button.addEventListener('click', () => {
                    // 移除同组中所有按钮的活跃状态
                    buttons.forEach(btn => btn.classList.remove('active'));
                    
                    // 为当前点击的按钮添加活跃状态
                    button.classList.add('active');
                    
                    // 获取目标面板ID
                    const panelId = button.getAttribute('data-target');
                    
                    // 只影响当前选项卡组的面板
                    if (tabGroup) {
                        document.querySelectorAll(`.tab-panels[data-tab-group="${tabGroup}"] .tab-panel`).forEach(panel => {
                            panel.classList.add('hidden');
                        });
                    } else {
                        // 处理没有分组的选项卡
                        const allPanels = document.querySelectorAll('.tab-panel');
                        allPanels.forEach(panel => {
                            if (panel.id !== panelId) {
                                panel.classList.add('hidden');
                            }
                        });
                    }
                    
                    // 显示目标面板
                    const targetPanel = document.getElementById(panelId);
                    if (targetPanel) {
                        targetPanel.classList.remove('hidden');
                    }
                });
            });
        });

/* 控制表格样式 */
            .data-table {
                @apply min-w-full divide-y divide-gray-200 bg-white rounded-lg shadow-sm border-collapse;
                border: 1px solid #e2e8f0;
            }

            /* 表头样式优化 - 字体加粗并保持原始大小写 */
            .data-table th {
                @apply px-3 py-2 text-center text-xs font-bold text-light-dark uppercase tracking-wider border border-gray-200;
                text-transform: none;
                background-color: #e6f7ff;
                position: sticky;
                top: 0;
                z-index: 10;
                white-space: nowrap; /* 防止表头文字换行导致高度增加 */
                height: 40px; /* 固定表头高度，避免因内容撑开 */
                box-shadow: 0 1px 1px -1px rgba(0, 0, 0, 0.1); /* 添加轻微阴影分隔 */
            }

            .data-table td {
                @apply px-4 py-3 whitespace-nowrap text-sm text-dark text-center border border-gray-200;
            }

            /* 行样式 */
            .data-table tr {
                @apply divide-y divide-gray-200 transition-colors duration-200;
            }

            /* 隔行变色效果 */
            .data-table tr:nth-child(even) {
                background-color: #f8fafc;
            }

            .data-table tr:nth-child(odd) {
                background-color: #ffffff;
            }

            /* 鼠标悬停效果 */
            .data-table tr:hover {
                @apply bg-blue-50; /* 悬停时使用浅蓝色背景 */
            }