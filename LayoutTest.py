from flask import Flask, render_template, jsonify, redirect, url_for, session, request
from datetime import datetime, timedelta
from functools import wraps
from pymongo import MongoClient as mc
import redis
import configparser
import threading
import pandas as pd
import numpy as np
from io import BytesIO
import uuid
import bcrypt
import os
import time
import random
import json
from parse_stg_log import parseUserMsg

app = Flask(__name__)
app.secret_key = os.urandom(24)  # 替换原固定 secret_key
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,                   # 防止 XSS 窃取 Cookie
    SESSION_COOKIE_SECURE=False,                    # 开发环境 False，生产环境需设为 True（HTTPS）
    SESSION_COOKIE_EXPIRES=None,                    # Cookie 随会话结束（关闭浏览器）过期
    SESSION_COOKIE_NAME='trade_monitor_session',    # 自定义 Cookie 名，避免与其他应用冲突
    SESSION_COOKIE_SAMESITE='Lax',                  # 防止 CSRF 攻击
)

# 设置会话有效期为30天(实际改为30s)
app.permanent_session_lifetime = timedelta(days=30)


# 订单状态字典
STATE_DICT = {
    0: "UNKNOWN",
    1: "已报",
    2: "部分成交",
    3: "全部成交",
    4: "部成部撤",
    5: "已撤",
    6: "拒绝",
}


AccInfo = {
    9: "UST",
    8: "LC" ,
    7: "苏劲",
    10: "wyy",
    6: "何晓凤",
    3: "付广南",
    1: "测试",
}

Usr_Info = {
    'admin':   {"passwd": "$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm", 'userid':1, 'permlev': 0, 'syslist': [1,2,3,4,5,6,7,8,9,10]},
    'wyf':     {"passwd": "$2a$10$0yu9Tz9X5c6k2.097LG3a.UzvrFO5aF2J2WaB0lQsBOHwCfCpWnxm", 'userid':2, 'permlev': 0, 'syslist': [1,2,3,4,5,6,7,8,9,10]},
    'zyb':     {"passwd": "$2a$10$kgwHWq07Dz2yf9CBfAl/VuRfW6ODusnpl05J1apwE//z.LSDlqO8C", 'userid':3, 'permlev': 0, 'syslist': [1,2,3,4,5,6,7,8,9,10]},
    'lwz':     {"passwd": "$2a$10$COCNVF93PR45PsfliptWYeNVDDYGsN1ICIqmZfttHO09UHqaOSpxK", 'userid':4, 'permlev': 0, 'syslist': [1,2,3,4,5,6,7,8,9,10]},
    'test':    {"passwd": "$2a$10$o/MvHU3hf/SHbUs7KF6gReogQAv6Shx19N8SRZv1vLZkU7klAbJ8C", 'userid':5, 'permlev': 1, 'syslist': []},  # 空syslist，需要手动配置
    'visitor': {"passwd": "$2a$10$meE7hiWLBGk0DNG/7E4Cr.Jgoxu9BS/whxKiAoWRGByosTrykWPD.", 'userid':6, 'permlev': 2, 'syslist': []},  # 空syslist，需要手动配置
}

OrdMsgInLine = {
    # "000001" : {'name': '平安银行',
    #             'canceloff': False,
    #             'UsrList': [
    #                 {'sysid': 1, 'usr': 'UST', 'vol':[188, 216]},
    #                 {'sysid': 3, 'usr': '苏劲', 'vol':[171, 562]},
    #                 {'sysid': 4, 'usr': '何晓凤', 'vol':[324, 845]},
    #                 {'sysid': 2, 'usr': 'LC', 'vol':[842, 1168]}
    #             ],
    #             'List50': [random.randint(1, 10000) for _ in range(50)],
    #             'QxList': [random.randint(1, 10000) for _ in range(200)],
    #           },
    # "000063" : {'name': '中兴通讯', 
    #             'canceloff': True,
    #             'UsrList': [
    #                 {'sysid': 1, 'usr': 'UST', 'vol':[8, 21]},
    #                 {'sysid': 2, 'usr': 'LC', 'vol':[121, 132]},
    #                 {'sysid': 4, 'usr': '何晓凤', 'vol':[52, 865]},
    #             ],
    #             'List50': [random.randint(1, 10000) for _ in range(50)],
    #             'QxList': [random.randint(1, 10000) for _ in range(200)],
    #           },
    # "300345" : {'name': '华民股份', 
    #             'canceloff': False,
    #             'UsrList': [
    #                 {'sysid': 1, 'usr': 'UST', 'vol':[18, 521]},
    #                 {'sysid': 2, 'usr': 'LC', 'vol':[321, 132]},
    #                 {'sysid': 4, 'usr': '何晓凤', 'vol':[352, 865]},
    #             ],
    #             'List50': [random.randint(1, 10000) for _ in range(50)],
    #             'QxList': [random.randint(1, 10000) for _ in range(200)],
    #           },
}

TradeHold = [
    {'sysid': 3, "usr": "苏劲",  "code": "300902", "codename": "国安达", 'sellable': 26100, 'curvol': 26100, 
     'value': 90.25, 'cost': 10.59, 'profit': 610000.00, 'off': True, 'uplimit': 15.21, 'downlimit': 13.32},
    {'sysid': 3, "usr": "苏劲",  "code": "601788", "codename": "光大证券", 'sellable': 0, 'curvol': 12900, 
     'value': 255.12, 'cost': 120.78, 'profit': -12614.91, 'off': False, 'uplimit': 19.18, 'downlimit': 16.54},
    {'sysid': 1, "usr": "UST",  "code": "002190", "codename": "成飞集成", 'sellable': 54000, 'curvol': 84000, 
     'value': 2020.16, 'cost': 48.79, 'profit': -17.60, 'off': False, 'uplimit': 48.79, 'downlimit': 45.32},
    {'sysid': 1, "usr": "UST", 'code': '300649', 'codename': "杭州园林", 'sellable': 159300, 'curvol': 174600, 
     'value': 32.68512, 'cost': 18.24, 'profit': 84506.39, 'off': False, 'uplimit': 21.32, 'downlimit': 18.57},
    {'sysid': 5, "usr": "何晓凤",  "code": "300902", "codename": "中油资本", 'sellable': 120900, 'curvol': 120900, 
     'value': 79, 'cost': 4.58, 'profit': 890000.00, 'off': False, 'uplimit': 9.88, 'downlimit': 7.56},
    {'sysid': 6, "usr": "测试",  "code": "002685", "codename": "华东重机", 'sellable': 34400, 'curvol': 34400, 
     'value': 29.11125698, 'cost': 8.62, 'profit': -18.15, 'off': False, 'uplimit': 8.62, 'downlimit': 6.15},
    {'sysid': 2, "usr": "LC",  "code": "600050", "codename": "中国联通", 'sellable': 73200, 'curvol': 73200, 
     'value': 46.51, 'cost': 5.89, 'profit': 34404.52, 'off': False, 'uplimit': 8.45, 'downlimit': 6.88},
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
    # {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已报", "price": 11.84, "local_id": '100012'},
    # {'sysid': 2, "usr": "LC", "code": "600000", "codename": "浦发银行", "vol": 2000, 'tradevol': 0, 'notradevol': 2000, "state": "已报", "price": 12.56, "local_id": '100016'},
    # {'sysid': 3, "usr": "苏劲", "code": "000001", "codename": "平安银行", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已报", "price": 11.84, "local_id": '100018'},
    # {'sysid': 5, "usr": "何晓凤", "code": "600000", "codename": "浦发银行", "vol": 6000, 'tradevol': 2000, 'notradevol': 4000, "state": "部分成交", "price": 12.56, "local_id": '100026'},
]

BuyOrdnotCancel = [
    # {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 1000, "tradevol": 1000, 'notradevol': 0, 'state': "全部成交", "price": 12.56, "local_id": '100012'},
    # {'sysid': 2, "usr": "LC", "code": "300542", "codename": "新晨科技", "vol": 2000, 'tradevol': 1200, 'notradevol': 800, 'state': "部成部撤", "price": 26.30, "local_id": '100018'},
    # {'sysid': 3, "usr": "苏劲", "code": "688788", "codename": "科思科技", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已撤", "price": 73.98, "local_id": '100128'},
    # {'sysid': 5, "usr": "何晓凤", "code": "002953", "codename": "日丰股份", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已拒绝", "price": 12.61, "local_id": '1000252'},
]

SellOrdinList = []
SellOrdnotCancel = []

MsgList = [
    {"time": "20240520 09:30:12", "content": "平安银行(000001)委托单已报", "type": "info", "syslist":[1,2,3,5]},
    {"time": "20240520 09:35:45", "content": "中国联通(600050)部分成交", "type": "success", "syslist":[2,3,6]},
    {"time": "20240520 10:10:23", "content": "科思科技(688788)委托单已撤", "type": "warning", "syslist":[1,3,5]},
    {"time": "20240520 11:20:56", "content": "日丰股份(002953)委托单已拒绝", "type": "error", "syslist":[1,2,4,6]},
]


Past_Hold = [
    {'user': 'test', 'code': '000001', 'codename': '平安银行', 'vol': 1000},
    {'user': 'test_1', 'code': '000001', 'codename': '平安银行', 'vol': 2000},
    {'user': 'test_2', 'code': '000001', 'codename': '平安银行', 'vol': 3000},
    {'user': 'test_3', 'code': '000001', 'codename': '平安银行', 'vol': 4000},
    {'user': 'test_4', 'code': '000001', 'codename': '平安银行', 'vol': 5000},
    {'user': 'test_3', 'code': '000004', 'codename': '平安银行', 'vol': 6000},
    {'user': 'test_2', 'code': '000003', 'codename': '平安银行', 'vol': 7000},
    {'user': 'test_1', 'code': '000002', 'codename': '平安银行', 'vol': 8000},
    {'user': 'test_2', 'code': '000003', 'codename': '平安银行', 'vol': 9000},
    {'user': 'test_3', 'code': '000004', 'codename': '平安银行', 'vol': 10000},
    {'user': 'test_4', 'code': '000005', 'codename': '平安银行', 'vol': 11000},
    {'user': 'test_3', 'code': '000002', 'codename': '平安银行', 'vol': 12000},
    {'user': 'test_2', 'code': '000003', 'codename': '平安银行', 'vol': 13000},
    {'user': 'test_1', 'code': '000004', 'codename': '平安银行', 'vol': 14000},
]


Current_Hold = [
    {'user': 'test', 'code': '000001', 'codename': '平安银行', 'vol': 3000},
    {'user': 'test_1', 'code': '000002', 'codename': '平安银行', 'vol': 3000},
    {'user': 'test_2', 'code': '000003', 'codename': '平安银行', 'vol': 3000},
    {'user': 'test_3', 'code': '000004', 'codename': '平安银行', 'vol': 3000},
]


User_StrOrd = [
    {'user': 'test', 'time': '09:50:21', 'symbol': '000001', 'codename': '平安银行'}, 
    {'user': 'test_1', 'time': '09:50:21', 'symbol': '000002', 'codename': '平安银行'}, 
    {'user': 'test_2', 'time': '09:50:21', 'symbol': '000003', 'codename': '平安银行'}, 
    {'user': 'test_3', 'time': '09:50:21', 'symbol': '000004', 'codename': '平安银行'}, 
]

User_SellOrd = [
    {"user": 'test', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
    {"user": 'test_1', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
    {"user": 'test_2', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
    {"user": 'test_3', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
]

Upper20Close = [{'code': '000001', 'codename': '平安银行', 'close20': 12.21, 'Lastpr': 13.15} ]
JHBuy2up = [
    {'code': '000001', 'codename': '平安银行', 'time': '092136','buy2vol': [1,2,3,4,5], 'buy2amt': 1234.5678, 'Is_Rise': True},
    {'code': '000002', 'codename': '万科A', 'time': '092316','buy2vol': [3,4,5,6,7], 'buy2amt': 5678.1234, 'Is_Rise': False},
]
FilterUptimeDict = {
    '300803':{"code": '300803', 'codename': "指南针", "uptimes": 5, 'time': 135710, 'last_pr': 53.53},
    '600598':{"code": '600598', 'codename': "北大荒", "uptimes": 7, 'time': 135710, 'last_pr': 18.98},
    '600358':{"code": '600358', 'codename': "ST联合", "uptimes": 10, 'time': 135710, 'last_pr': 4.30},
    '002141':{"code": '002141', 'codename': "*ST贤丰", "uptimes": 8, 'time': 135710, 'last_pr': 1.75}
}

UpRateRank_CYB = [
    {"rank": 1, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 2, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 3, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 4, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 5, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 6, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 7, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 8, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 9, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    {"rank": 10, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
]

UpRateRank_KCB = [
    {"rank": 1, "code": "600000", "codename": "浦发银行", "uprate_1min": "2.7%", "uprate_3min": "0.7%", "uprate_5min": "3.7%"}
]

UpRateRank = {
    "CYB": UpRateRank_CYB, 
    "KCB": UpRateRank_KCB
}

Rank = [
    {"002436-093541": {'ust':3356256, 'rem': 3356248, 'lc':3356259, 'rem2': 3356261}},
    {"002622-102135": {'ust':8356211, 'rem': 8356261, 'lc':8356235, 'rem2': 8356218}},
]

UplimitSnapShot = [
    {"001257-093230": {'VolList': [1, 2, 3, 4, 5, 6, 7],         "user1": [{'msg': 'test_11'}, [1, 2]], "user2": [{'msg': 'test_21'}, [3, 6]]}},
    {"600125-102418": {'VolList': [11, 12, 13, 14, 15, 16, 17],  "user1": [{'msg': 'test_12'}, [11, 12]], "user2": [{'msg': 'test_22'}, [15, 17]]}},
    {"300324-132856": {'VolList': [21, 22, 23, 24, 25, 26, 27],  "user1": [{'msg': 'test_13'}, [24, 27]], "user2": [{'msg': 'test_23'}, [21, 25]]}},
]

OrdMsg = [
    {'code': '000001', 'CodeName': '平安银行', 'local_id': 100001, 'vol': 5000, 'state': '已报', 'stg_name': 'B1Vol', 
    'clx_stg': 'B1AMT', 'usr': 'test', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
    {'code': '000002', 'CodeName': '万科A', 'local_id': 100002, 'vol': 8000, 'state': '已报', 'stg_name': 'B1Vol', 
    'clx_stg': 'B1AMT', 'usr': 'test_1', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
    {'code': '600351', 'CodeName': '亚宝药业', 'local_id': 100003, 'vol': 12000, 'state': '已报', 'stg_name': 'B1Vol', 
    'clx_stg': 'B1AMT', 'usr': 'test', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'}
]

GTDataList = [
    {'usr': '昊阳3号_苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
    'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 631, '回报时间': 2.256},
    {'usr': '昊阳3号_苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
    'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 638, '回报时间': 2.256},  
]

StockListLen = {"Ver2": 0, "Ver3": 0}


# ---------------------- 在线用户管理（支持多点登录监控） ----------------------
# 在线用户字典：key=会话ID，value=用户信息（线程安全）
online_users = {}
online_users_lock = threading.Lock()  # 保护在线用户列表的线程锁

def clean_expired_online_users():
    """定期清理过期会话(30分钟未活动),避免内存泄漏"""
    expiration = timedelta(minutes=30).total_seconds()  # 过期阈值
    while True:
        current_time = time.time()
        with online_users_lock:
            # 筛选过期会话ID
            expired_sessions = [
                sid for sid, info in online_users.items()
                if current_time - info['last_active_time'] > expiration
            ]
            # 移除过期用户
            for sid in expired_sessions:
                del online_users[sid]
        time.sleep(300)  # 每5分钟检查一次


# ---------------------- 登录验证装饰器 ----------------------
def login_required_with_activity(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login'))
        
        # 获取会话ID的正确方式 - 通过配置获取Cookie名称
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
        session_id = request.cookies.get(cookie_name)
        
        if session_id:
            current_time = time.time()
            with online_users_lock:
                if session_id in online_users:
                    online_users[session_id]['last_active_time'] = current_time
        
        return f(*args, **kwargs)
    return decorated


def MongoLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)

    # 登录行情数据库
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    user = conf.get(sec, "user")
    pwd = conf.get(sec, "pwd")
    uri = 'mongodb://{}:{}@{}:{}'.format(user, pwd, server, port)
    print(uri)
    client  = mc(uri)

    return client


# 登录redis
def RedisLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    db = conf.get(sec, "db_num")
    use_ssl = conf.getint(sec, "use_ssl")
    if not use_ssl:
        client = redis.Redis(host=server, port=port, db=db)
        print("{}:{} db={}".format(server, port, db))
    else:
        # 定义证书文件路径
        ca_file = conf.get(sec, "cert_auth")
        cert_file = conf.get(sec, "cert")
        key_file = conf.get(sec, "key")
        
        # 连接到Redis服务器，指定SSL上下文和端口
        client = redis.Redis(host=server, port=port, db=db, ssl=True, ssl_cert_reqs='required', 
                                ssl_ca_certs=ca_file, ssl_certfile=cert_file, ssl_keyfile=key_file)
        print("{}:{} db={} using ssl".format(server, port, db))

    return client


def GetSymbolDict(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    SymbolDict = {}
    for data in table.find():
        SymbolDict[data['symbol']] = {'name': data['name'], 
                                      'close_20': data['max_close_20'] }

    return SymbolDict


def GetRedisStream(client, stream_key, stream_id):
    List50Dict = {}
    parsed_data = []

    response = client.xread(streams={stream_key: stream_id}, count=100)

    if response:
        # messages 是一个列表，每个元素是 (stream_key, messages)
        for key, messages in response:
            for msg_id, fields in messages:
                try:
                    # fields 是字典类型，直接使用
                    parsed_data.append(fields)
                    stream_id = msg_id  # 更新 last_id
                except Exception as e:
                    continue

    for item in parsed_data:
        try:
            # 转换 bytes 到字符串
            decoded = {k.decode('utf-8'): v.decode('utf-8') for k, v in item.items()}
            # 解析 message 字段
            message_str = decoded.get("message", "")
            if message_str:
                message_data = json.loads(message_str)
            Code = message_data.get("code", "")
            VolList = message_data.get("vol_list", [])
            List50Dict[Code] = VolList
        except Exception as e:
            continue

    # for key, value in List50Dict.items():
    #     print(key, value)

    return List50Dict, stream_id



def GetBaseInfo(client, OrdMsgInLine: dict, SymbolDict: dict):
    # OrdMsgInLine = {
    #     "000001" : {'name': '平安银行',
    #                 'canceloff': False,
    #                 'UsrList': {
    #                     9: {'usr': 'UST', 'vol':[52, 16]},
    #                     7: {'usr': '苏劲', 'vol':[71, 62]},
    #                     6: {'usr': '何晓凤', 'vol':[34, 85]},
    #                     8: {'usr': 'LC', 'vol':[35, 18]},
    #                 },
    #                 'List50': [random.randint(1, 100) for _ in range(50)],
    #                 'QxList': [random.randint(1, 100) for _ in range(200)],
    #                 },
    #     "000063" : {'name': '中兴通讯', 
    #                 'canceloff': True,
    #                 'UsrList': {
    #                     9: {'usr': 'UST', 'vol':[8, 21]},
    #                     8: {'usr': 'LC', 'vol':[121, 132]},
    #                     6: {'usr': '何晓凤', 'vol':[52, 865]},
    #                 },
    #                 'List50': [random.randint(1, 10000) for _ in range(50)],
    #                 'QxList': [random.randint(1, 10000) for _ in range(200)],
    #                 },
    #     "300345" : {'name': '华民股份', 
    #                 'canceloff': False,
    #                 'UsrList': {
    #                     9: {'usr': 'UST', 'vol':[18, 521]},
    #                     8: {'usr': 'LC', 'vol':[321, 132]},
    #                     6: {'usr': '何晓凤', 'vol':[352, 865]},
    #                 },
    #                 'List50': [random.randint(1, 10000) for _ in range(50)],
    #                 'QxList': [random.randint(1, 10000) for _ in range(200)],
    #                 },
    #     "002040" : {'name': '南京港', 
    #                 'canceloff': False,
    #                 'UsrList': {
    #                     9: {'usr': 'UST', 'vol':[1236, 5121]},
    #                     7: {'usr': '苏劲', 'vol':[8512, 981]},
    #                     6: {'usr': '何晓凤', 'vol':[352, 865]},
    #                 },
    #                 'List50': [random.randint(1, 10000) for _ in range(50)],
    #                 'QxList': [random.randint(1, 10000) for _ in range(200)],
    #                 },
    # }

    BuyOrdCancelable = []
    BuyOrdNotCancelable = []
    SellOrdCancelable = []
    SellOrdNotCancelable = []
    OrdTable = client["UST_Cloud"]["userorder"]
    TestCode = ['000001', '600000']

    for data in OrdTable.find():
        userid = data['account_id']
        if userid not in AccInfo.keys():
            continue
        # 股票代码
        Code = data['code']
        # 股票名称
        if Code in SymbolDict.keys():
            CodeName = SymbolDict[Code]['name']
        else:
            CodeName = Code

        OrdState = STATE_DICT[data['order_state']] if data['order_state'] in  STATE_DICT.keys() else "未知"

        # 买入订单
        if data['side'] == 1:
            if data["cancelable"] == True:
                # {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已报", "price": 11.84, "local_id": '100012'},
                BuyOrdCancelable.append({"sysid": userid, "usr": AccInfo[userid], "code": Code, "codename": CodeName, 
                                         "vol": data['vol'], "tradevol": data["trade_vol"], "notradevol": data["residual_vol"], 
                                         "state": OrdState, "price": data["price"], "local_id": data["order_id"]})
                if Code not in OrdMsgInLine.keys():
                    # 构造可撤队列时剔除测试单
                    if Code in TestCode:
                        continue
                    OrdMsgInLine[Code] = {'name': CodeName, 'canceloff':  False,
                                          'UsrList': {userid: {'usr': AccInfo[userid], 'vol': [data['vol']/100]}} 
                                       }
                else:
                    if userid in OrdMsgInLine[Code]['UsrList'].keys() and (data['vol']/100) not in OrdMsgInLine[Code]['UsrList'][userid]['vol']:
                        OrdMsgInLine[Code]['UsrList'][userid]['vol'].append(data['vol']/100)
                    else:
                        OrdMsgInLine[Code]['UsrList'][userid] = {'usr': AccInfo[userid], 'vol': [data['vol']/100]}
            else:
                BuyOrdNotCancelable.append({"sysid": userid, "usr": AccInfo[userid], "code": Code, "codename": CodeName, 
                                         "vol": data['vol'], "tradevol": data["trade_vol"], "notradevol": data["residual_vol"], 
                                         "state": OrdState, "price": data["price"], "local_id": data["order_id"]})
        # 卖出订单
        elif data['side'] == 2:
            if data["cancelable"] == True:
                SellOrdCancelable.append({"sysid": userid, "usr": AccInfo[userid], "code": Code, "codename": CodeName, 
                                          "vol": data['vol'], "tradevol": data["trade_vol"], "notradevol": data["residual_vol"], 
                                          "state": OrdState, "price": data["price"], "local_id": data["order_id"]})
            else:
                SellOrdNotCancelable.append({"sysid": userid, "usr": AccInfo[userid], "code": Code, "codename": CodeName, 
                                             "vol": data['vol'], "tradevol": data["trade_vol"], "notradevol": data["residual_vol"], 
                                             "state": OrdState, "price": data["price"], "local_id": data["order_id"]})
    
    return OrdMsgInLine, BuyOrdCancelable, BuyOrdNotCancelable, SellOrdCancelable, SellOrdNotCancelable


def update_basedata():
    pass

def update_usrinfo():
    return Usr_Info

def update_past_hold():
    return Past_Hold

def update_hold():
    return Current_Hold

def update_UsrOrd():
    return User_StrOrd

def update_SellOrd():
    return User_SellOrd

def update_upper20close():
    return Upper20Close

def update_jhbuy2():
    return JHBuy2up

def update_rank():
    return Rank

def update_snapshot():
    return UplimitSnapShot

def update_stocklist():
    return StockListLen

def process_csv_file(period, df):
    Key = f'Ver{period[0]}'
    if Key in StockListLen.keys():
        StockListLen[Key] = len(df)
        if len(df) > 0:
            return True, 'suc'
        else:
            return False, 'csv has no data'
    else:
        return False, f'no keynamed{Key}'
# ---- 策略日志(消息列表)全局变量 ----
StgLogList = []                        # 解析后的策略日志列表
StgLogList_lock = threading.Lock()     # 线程锁保护

_config = './config.ini'
# 连接到 47-MongoDB
mongo_sec = 'mongo-47'
client_47 = MongoLogin(_config, mongo_sec)

# 连接到 47-redis
redis_sec = 'redis-47'
client_r_47 = RedisLogin(_config, redis_sec)

# 初始化股票列表/20日收高以及用户name
basename   = "Stock_Info"
tablename  = "StockFactor"
SymbolDict = GetSymbolDict(client_47, basename, tablename)

# 构建 account_id → 用户名 映射（供 parseUserMsg 使用）
# AccInfo 的 key 是 int，需要转为 str
AccountDict = {str(k): v for k, v in AccInfo.items()}


def update_stg_log():
    """后台线程：从Redis usr_log Stream读取策略日志并解析"""
    global StgLogList
    last_id = '0-0'  # 从头开始读取
    
    while True:
        try:
            # 每次读取最近500条（xrevrange 倒序读最新的）
            entries = client_r_47.xrevrange('usr_log', '+', '-', count=500)
            
            if entries:
                raw_data = []
                for entry_id, fields in entries:
                    # Redis返回的 field name 可能是 bytes
                    user_log_key = b'user_log' if b'user_log' in fields else 'user_log'
                    raw_json = fields.get(user_log_key, b'{}')
                    if isinstance(raw_json, bytes):
                        raw_json = raw_json.decode('utf-8')
                    raw_data.append(raw_json)
                
                # 解析策略日志
                parsed = parseUserMsg(raw_data, SymbolDict, AccountDict)
                
                with StgLogList_lock:
                    StgLogList = parsed
        
        except Exception as e:
            print(f"[update_stg_log] Error: {e}")
        
        time.sleep(5)  # 每5秒刷新

def update_ordmsginline():
    global OrdMsgInLine
    global BuyOrdinList
    global BuyOrdnotCancel
    global SellOrdinList
    global SellOrdnotCancel
    OrdMsgInLine     = {}
    BuyOrdinList     = []
    BuyOrdnotCancel  = []
    SellOrdinList    = []
    SellOrdnotCancel = []
    LastList50Id     = 0
    LastQxId         = 0
    now = datetime.now()                                             # 获取当前时间
    Today = now.strftime("%Y%m%d")                                   # 获取当前日期

    while True:
        # 1-获取当前可撤股票代码/股票名称/可撤状态/报单数量,匹配用户权限
        OrdMsgInLine, BuyOrdinList, BuyOrdnotCancel, SellOrdinList, SellOrdnotCancel = GetBaseInfo(client_47, OrdMsgInLine, SymbolDict)
        # 2-获取50档信息
        AllList50, LastList50Id = GetRedisStream(client_r_47, 'SZticksnap', LastList50Id)
        # 3-获取全息信息
        AllListQX, LastQxId = GetRedisStream(client_r_47, 'SZtickstream', LastQxId)

        for key, value in OrdMsgInLine.items():
            if key in AllList50.keys():
                OrdMsgInLine[key]['List50'] = AllList50[key]
            else:
                OrdMsgInLine[key]['List50'] = []
            if key in AllListQX.keys():
                OrdMsgInLine[key]['QxList'] = AllListQX[key]
            else:
                OrdMsgInLine[key]['QxList'] = []
        
        # 判断是否跨天,跨天则清除缓存
        if now.strftime("%Y%m%d") != Today:
            OrdMsgInLine     = {}
            BuyOrdinList     = []
            BuyOrdnotCancel  = []
            SellOrdinList    = []
            SellOrdnotCancel = []
            LastList50Id     = 0
            LastQxId         = 0
            Today = now.strftime("%Y%m%d")
        
        # print(len(OrdMsgInLine), len(BuyOrdinList), len(BuyOrdnotCancel), len(SellOrdinList) )
        now = datetime.now()
        time.sleep(10)


def update_tradehold():
    return TradeHold

def update_usrasset():
    return UsrAsset

def update_msglist():
    """返回策略日志列表（从Redis usr_log解析）"""
    with StgLogList_lock:
        return list(StgLogList)  # 返回副本避免并发问题s

threads = [
    # 线程1 更新基础数据(股票名称字典/20日收高/用户名称字典)
    threading.Thread(target=update_basedata),
    # 线程1 昨持仓线程
    threading.Thread(target=update_past_hold),
    # 线程2 今持仓线程
    threading.Thread(target=update_hold),
    # 线程3 统计用户启动策略线程
    threading.Thread(target=update_UsrOrd),
    # 线程4 卖出信息统计线程
    threading.Thread(target=update_SellOrd),
    # 线程5 更新高于20日收/涨幅排名/涨停次数
    threading.Thread(target=update_upper20close),
    # 线程6 更新集合买二量
    threading.Thread(target=update_jhbuy2),
    # 线程7 更新二期用户报单&排名线程
    threading.Thread(target=update_rank),
    # 线程8 更新所有用户排单及涨停队列
    threading.Thread(target=update_snapshot),
    # 线程9 更新用户上传代码表
    threading.Thread(target=update_stocklist),
    # 线程10：过期会话清理线程
    threading.Thread(target=clean_expired_online_users), 
    # 以下是交易监控线程
    # 线程11：用户可撤单列表/买卖委托
    threading.Thread(target=update_ordmsginline),
    # 线程12：交易用户持仓
    threading.Thread(target=update_tradehold),
    # 线程13: 交易用户资金
    threading.Thread(target=update_usrasset),
    # 线程N：策略日志(消息列表)从Redis usr_log读取
    threading.Thread(target=update_stg_log),ss
]


# 启动各个线程
for thread in threads:
    thread.daemon = True
    thread.start()


# 全局变量：跟踪上传任务状态（线程安全）
upload_lock  = threading.Lock()  # 确保上传操作的线程安全
task_lock    = threading.Lock()  # 保护upload_tasks的线程锁
upload_tasks = {}


# ---------------------- 核心路由 ----------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        error_msg = session.pop('error_msg', None)
        return render_template('login.html', error_msg=error_msg)
    
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()
    error_msg = ""

    user_data = None
    if username in Usr_Info.keys():
        user_data = Usr_Info[username]
    
    if not user_data:
        error_msg = "用户不存在"
    else:
        if not bcrypt.checkpw(password.encode('utf-8'), user_data['passwd'].encode('utf-8')):
            error_msg = "密码错误"
        else:
            # 登录成功，初始化会话
            session['username'] = username
            session['userid'] = user_data['userid']
            session['permlev'] = user_data['permlev']
            session.permanent = True
            
            # 获取会话ID并记录在线用户
            cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
            session_id = request.cookies.get(cookie_name)
            
            if session_id:  # 确保会话ID存在
                client_ip = request.remote_addr
                login_time = time.time()
                with online_users_lock:
                    online_users[session_id] = {
                        'username': username,
                        'userid': user_data['userid'],
                        'login_time': login_time,
                        'last_active_time': login_time,
                        'ip': client_ip
                    }
            
            return redirect(url_for('index'))

    session['error_msg'] = error_msg
    return redirect(url_for('login'))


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
    ord_msg_inline_data = {}
    for code, ord_info in OrdMsgInLine.items():
        # 检查该股票是否有用户有权限的Usr记录
        has_perm = any(sysid in user_syslist for sysid in ord_info['UsrList'])
        if has_perm:
            ord_msg_inline_data[code] = ord_info

    # - 持仓数据：TradeHold（按sysid过滤）
    trade_hold_data = [item for item in update_tradehold() if item['sysid'] in user_syslist]
    
    # - 用户信息数据：UsrAsset（按sysid过滤）
    usr_asset_data = [item for item in update_usrasset() if item['sysid'] in user_syslist]
    
    # - 买委托数据：BuyOrdinList + BuyOrdnotCancel（按sysid过滤）
    buy_ordin_all = BuyOrdinList + BuyOrdnotCancel
    buy_ordin_data = [item for item in buy_ordin_all if item['sysid'] in user_syslist]
    
    # - 卖委托数据：SellOrdinList + SellOrdnotCancel（按sysid过滤）
    sell_ordin_all = SellOrdinList + SellOrdnotCancel
    sell_ordin_data = [item for item in sell_ordin_all if item['sysid'] in user_syslist]
    
    # - 消息列表：策略日志（按account_id过滤，匹配用户syslist权限）
    msg_list_data = [
        item for item in update_msglist()
        if item.get('account_id') in user_syslist
    ]

    return render_template('index_layout.html',
                           usr_info       = Usr_Info,
                           acc_info       = AccInfo,
                           username       = session['username'],
                           userid         = session['userid'],
                           permlev        = session['permlev'],          # 登录校验部分
                           
                           syslist        = user_syslist,                # 传递当前用户的账户列表
                           isconfig       = IsConfig,                    # 传递配置状态（用于前端提示）
 
                           # 新增过滤后的数据
                           ord_msg_inline = ord_msg_inline_data,         # 撤单界面数据
                           trade_hold     = trade_hold_data,             # 持仓数据
                           usr_asset      = usr_asset_data,              # 用户信息数据
                           buy_ordin      = buy_ordin_data,              # 买委托数据
                           sell_ordin     = sell_ordin_data,             # 卖委托数据
                           msg_list       = msg_list_data,               # 消息列表数据

                           ord_msg      = OrdMsg,
                           past_hold    = Past_Hold,
                           hold         = Current_Hold,
                           userord      = User_StrOrd,
                           sellord      = User_SellOrd,
                           byd20close   = Upper20Close,
                           jhup         = JHBuy2up,
                           rank         = Rank,
                           snap_list    = UplimitSnapShot,
                           gtdata       = GTDataList,
                           upraterank   = UpRateRank,
                           UplimitNum   = FilterUptimeDict,
                           stocklist    = StockListLen,
                        )


# ---------------------- 3. 登出路由 ----------------------
@app.route('/logout')
def logout():
    if 'username' in session:
        # 获取当前会话ID并从在线用户列表中移除
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
        session_id = request.cookies.get(cookie_name)
        
        if session_id:
            with online_users_lock:
                if session_id in online_users:
                    del online_users[session_id]
    session.clear()
    return redirect(url_for('login'))


# ---------------------- 3.在线用户查询接口(管理员专用 permlev=0可查) ----------------------
@app.route('/get_online_users')
@login_required_with_activity
def get_online_users():
    # 仅管理员(permlev=0)可查看在线用户
    if session['permlev'] != 0:
        return jsonify({"status": "error", "msg": "权限不足"}), 403
    
    # 格式化在线用户数据（时间戳转可读格式）
    with online_users_lock:
        formatted_users = [
            {
                '会话ID': sid,
                '用户名': info['username'],
                '用户ID': info['userid'],
                '登录IP': info['ip'],
                '登录时间': datetime.fromtimestamp(info['login_time']).strftime('%Y-%m-%d %H:%M:%S'),
                '最后活动时间': datetime.fromtimestamp(info['last_active_time']).strftime('%Y-%m-%d %H:%M:%S')
            }
            for sid, info in online_users.items()
        ]
    
    return jsonify({
        "status": "success",
        "在线用户数": len(formatted_users),
        "在线用户列表": formatted_users
    })

# ---------------------- 4.用户配置路由 --------------------
@app.route('/update-user-config', methods=['POST'])
@login_required_with_activity
def update_user_config():
    try:
        data = request.get_json()
        new_syslist = data.get('syslist', [])
        
        # 验证syslist中的值是否有效
        valid_ids = AccInfo.keys()
        for id in new_syslist:
            if id not in valid_ids:
                return jsonify({'success': False, 'message': f'无效的ID: {id}'})
        
        # 更新用户信息中的syslist
        username = session['username']
        if username in Usr_Info.keys():
            Usr_Info[username]['syslist'] = new_syslist
                
        
        # 如果需要持久化存储，可以在这里添加保存到数据库的逻辑
        
        return jsonify({'success': True, 'message': '配置已更新'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# ---------------------- 5.测试接口 ----------------------
@app.route('/test_trading', methods=['POST'])
@login_required_with_activity
def test_trading():
    data = request.get_json()
    return jsonify({
        "status": "success",
        "当前用户": session['username'],
        "用户ID": session['userid'],
        "接收消息": data.get('msg', '默认消息'),
        "会话ID": session.sid  # 多端登录时，会话ID不同
    })


# 分支路由
# 路由1  昨持仓线程
@app.route('/get_past_hold')
@login_required_with_activity
def get_past_hold():
    return jsonify(Past_Hold)

# 路由2 今持仓线程
@app.route('/get_current_hold')
@login_required_with_activity
def get_current_hold():
    return jsonify(Current_Hold)

# 路由3 统计用户启动策略线程
@app.route('/get_usr_str_ord')
@login_required_with_activity
def get_usr_str_ord():
    return jsonify(User_StrOrd)

# 路由4 统计用户卖出单
@app.route('/get_usr_sellord')
def get_usr_sellord():
    return jsonify(User_SellOrd)

# 路由5 统计用户报撤单信息
@app.route('/get_ord_msg')
@login_required_with_activity
def get_ord_msg():
    return jsonify(OrdMsg)

# 路由6 统计当前价格高于20日收
@app.route('/get_last_20_high')
@login_required_with_activity
def get_last_20_high():
    return jsonify(Upper20Close)

# 路由7 集合买二量递增
@app.route('/get_jhbuy2_up')
@login_required_with_activity
def get_jhbuy2_up():
    return jsonify(JHBuy2up)

# 路由8 更新涨停瞬间数据
@app.route('/get_uplimit_snapshot')
@login_required_with_activity
def get_uplimit_snapshot():
    return jsonify(UplimitSnapShot)

# 路由9 更新排名数据
@app.route('/get_rank')
@login_required_with_activity
def get_rank():
    return jsonify(Rank)

# 路由10 更新沪深涨幅榜数据
@app.route('/get_upraterank')
@login_required_with_activity
def get_upraterank():
    return jsonify(UpRateRank)

# 路由11 更新涨停次数
@app.route('/get_uplimitnum')
@login_required_with_activity
def get_uplimitnum():
    return jsonify(FilterUptimeDict)

#路由12 更新柜台数据
@app.route('/get_gtdata')
@login_required_with_activity
def get_gtdata():
    return jsonify(GTDataList)

# 路由13 更新mongod-stocklist数据库状态
@app.route('/updateStockList')
@login_required_with_activity
def update_stock_list():
    return jsonify(StockListLen)

# 路由14 更新上传代码表结果msg
@app.route('/upload', methods=['POST'])
@login_required_with_activity
def upload_file():
    """处理文件上传"""
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "未找到文件"})
    
    file = request.files['file']
    period = request.form.get('period')
    
    if not period or period not in ['2期', '3期']:
        return jsonify({"success": False, "message": "无效的按钮"})
    
    if file.filename == '':
        return jsonify({"success": False, "message": "未选择文件"})
    
    if file and file.filename.endswith('.csv'):
        try:
            # 读取文件内容，尝试支持多种编码
            file_binary = BytesIO(file.stream.read())
            try:
                df = pd.read_csv(file_binary, encoding='gbk')
            except UnicodeDecodeError:
                file_binary.seek(0)  # 重置文件指针
                df = pd.read_csv(file_binary, encoding='utf-8')
            
            # 生成唯一任务ID
            task_id = str(uuid.uuid4())
            # 初始化任务状态
            with task_lock:
                upload_tasks[task_id] = {
                    'status': 'processing',
                    'message': f"{period}代码表正在上传处理中"
                }
            
            # 处理CSV文件（带任务ID跟踪）
            def process_and_update(task_id):
                with upload_lock:  # 确保与更新线程互斥
                    success, message = process_csv_file(period, df)
                # 更新任务状态
                with task_lock:
                    if success:
                        upload_tasks[task_id] = {
                            'status': 'success',
                            'message': message
                        }
                    else:
                        upload_tasks[task_id] = {
                            'status': 'failure',
                            'message': message
                        }
                # 30秒后清理任务（避免内存泄漏）
                threading.Timer(30, lambda: upload_tasks.pop(task_id, None)).start()
            
            threading.Thread(target=process_and_update, args=(task_id,)).start()
            return jsonify({
                "success": True, 
                "task_id": task_id,
                "message": "文件上传中，请稍候..."
            })
        except Exception as e:
            return jsonify({"success": False, "message": f"上传失败: {str(e)}"})
    else:
        return jsonify({"success": False, "message": "请上传CSV格式的文件"})


# 路由15：代码表上传任务状态
@app.route('/get_upload_status/<task_id>')
@login_required_with_activity
def get_upload_status(task_id):
    with task_lock:
        if task_id in upload_tasks:
            return jsonify(upload_tasks[task_id])
        else:
            return jsonify({
                'status': 'invalid', 
                'message': '任务ID不存在'
            })

   
@app.route('/api/manual-sell/preview', methods=['POST'])
@login_required_with_activity
def manual_sell_preview():
    try:
        data = request.get_json()
        username = data.get('username')
        stock_code = data.get('stock_code')
        target_usr = data.get('target_usr')
        sell_mode = data.get('sell_mode')  # 'volume' 或 'position'
        volume = data.get('volume')
        position_rate = data.get('position_rate')
        specified_price = data.get('specified_price')

        # 获取当前用户配置的账户列表
        current_user = Usr_Info[username]
        syslist = current_user.get('syslist', [])
        
        # 获取所有目标账户的持仓数据
        trade_hold = update_tradehold()
        target_holds = [h for h in trade_hold if h['sysid'] in syslist and h['code'] == stock_code]
        
        preview_list = []
        for hold in target_holds:
            usr = hold['usr']
            codename = hold['codename']
            sellable = hold['sellable']  # 可卖持仓量
            
            # 计算卖出数量（优化逻辑）
            if sell_mode == 'volume':
                # 按数量：min(可卖持仓, 输入数量)
                sell_volume = min(sellable, volume)
            else:
                # 按仓位：持仓量 * 百分比，四舍五入到整百，不超过可卖
                raw_volume = hold['curvol'] * (position_rate / 100)
                sell_volume = round(raw_volume / 100) * 100  # 四舍五入到整百
                sell_volume = min(sell_volume, sellable)  # 不超过可卖
                sell_volume = max(sell_volume, 100)  # 最低100股（可根据规则调整）
            
            preview_list.append({
                'usr': usr,
                'code': stock_code,
                'codename': codename,
                'sellable': sellable,
                'sell_volume': sell_volume,
                'sell_price': specified_price
            })
        
        return jsonify({'success': True, 'preview_list': preview_list})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    

# 交易终端主数据接口
@app.route('/api/trading-terminal/data', methods=['POST'])
@login_required_with_activity
def trading_terminal_data():
    try:
        data = request.get_json()
        username = data.get('username')
        syslist = data.get('syslist', [])
        
        # 过滤掉未配置的账户
        filtered_ord = {
            code: info for code, info in OrdMsgInLine.items()
            if any(sysid in syslist for sysid in info['UsrList'])
        }
        
        trade_hold = [h for h in update_tradehold() if h['sysid'] in syslist]
        usr_asset = [a for a in update_usrasset() if a['sysid'] in syslist]
        buy_ordin_all = BuyOrdinList + BuyOrdnotCancel
        buy_ordin = [o for o in buy_ordin_all if o['sysid'] in syslist]
        sell_ordin_all = SellOrdinList + SellOrdnotCancel
        sell_ordin = [o for o in sell_ordin_all if o['sysid'] in syslist]
        msg_list = [
            m for m in update_msglist()
            if any(s in syslist for s in m['syslist'])
        ]
        
        return jsonify({
            'success': True,
            'ord_msg_inline': filtered_ord,
            'trade_hold': trade_hold,
            'usr_asset': usr_asset,
            'buy_ordin': buy_ordin,
            'sell_ordin': sell_ordin,
            'msg_list': msg_list
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# 全息数据接口
@app.route('/api/hologram/data', methods=['POST'])
@login_required_with_activity
def hologram_data():
    try:
        data = request.get_json()
        stock_code = data.get('stock_code')
        ord_info = OrdMsgInLine.get(stock_code, {})
        return jsonify({'success': True, 'ord_info': ord_info})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# 切换撤单状态接口
@app.route('/api/toggle-cancel', methods=['POST'])
@login_required_with_activity
def toggle_cancel():
    try:
        data = request.get_json()
        username = data.get('username')
        stock_code = data.get('stock_code')
        # 此处添加切换撤单状态的业务逻辑
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

# 执行撤单接口
@app.route('/api/do-cancel', methods=['POST'])
@login_required_with_activity
def do_cancel():
    # 类似切换撤单逻辑，添加执行撤单的业务代码
    pass

# 切换卖出状态接口
@app.route('/api/toggle-sell', methods=['POST'])
@login_required_with_activity
def toggle_sell():
    # 持仓卖出状态切换逻辑
    pass

# 委托撤单接口
@app.route('/api/ord-cancel', methods=['POST'])
@login_required_with_activity
def ord_cancel():
    # 委托列表撤单逻辑
    pass

# 自动卖接口
@app.route('/api/auto-sell', methods=['POST'])
@login_required_with_activity
def auto_sell():
    # 自动卖业务逻辑
    pass

# 手动卖接口
@app.route('/api/manual-sell', methods=['POST'])
@login_required_with_activity
def manual_sell():
    # 手动卖业务逻辑
    pass

# 路由: 策略日志(消息列表)数据接口
@app.route('/get_stg_log')
@login_required_with_activity
def get_stg_log():
    """返回最新策略日志数据（供前端AJAX刷新）"""
    with StgLogList_lock:
        return jsonify(list(StgLogList))
    



if __name__ == '__main__':
    app.run(debug=True, port=6006)
