from flask import Flask, render_template, jsonify
from pymongo import MongoClient as mc
import time
from datetime import datetime
import redis
import configparser
import json
import threading
import uuid

app = Flask(__name__)
MsgList = []  # 存储字典，格式: {"id": "...", "content": "...", "level": "...", "played": False, "timestamp": "..."}
Front2_UsrDict = {
    3 : "付广南",
    5 : "魏力",
    6 : "何晓凤",
    7 : "苏劲",
    8 : "LC",
    9 : "UST",
    10: "王媛媛"
}
SymbolDict = {}

# 登陆mongo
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
        ca_file = conf.get(sec, "cert_auth")
        cert_file = conf.get(sec, "cert")
        key_file = conf.get(sec, "key")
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


def GetRedisMsg(client, Locat: int):
    msg_list = []
    list_data = client.lrange('systemlog', Locat, -1)
    parsed_data = []
    for item in list_data:
        try:
            parsed_data.append(json.loads(item))
        except json.JSONDecodeError as e:
            continue
        except Exception as err:
            continue
    for data in parsed_data:
        try:
            if data['msg_type'] in [5, 34,35,36,37,38]:
                code = data['code']  # 6位数编码
                market = 'SH' if data['code'][0] == '6' else 'SZ'
                if code in SymbolDict.keys():
                    codename = SymbolDict[code]['name']
                else:
                    codename = market + code
                if data['account_id'] in Front2_UsrDict.keys():
                    Acc = Front2_UsrDict[data['account_id']]
                else:
                    Acc = data['account_id']
                content = ""
                msg = data['context']
                level = "info"
                
                # 卖出
                if data['msg_type'] in [34, 35]:
                    if "Turn_" not in msg:
                        continue
                    IsOff = "关闭" if msg.split("Turn_")[1].split(" ")[0] == 'Off' else "开启"
                    if "Cancel" in msg:
                        Action = "撤单"
                    else:
                        Action = "卖出"
                    content = f"账户{Acc} {IsOff} {code} {codename} {Action}策略"
                    Vol = ""
                    level = "info"
                elif data['msg_type'] == 36:
                    OrdNum = msg.split("Ord[")[1].split("]")[0]
                    Vol = msg.split("][")[1].split("]")[0]  # 数量（如12345、678900）
                    Time = msg.split("Trade in ")[1].split(" seconds")[0]
                    content = f"账户{Acc} {code} {codename} {OrdNum}号订单 数量{Vol} 即将在{Time}秒后成交"
                    level = "info"
                # 成交
                elif data['msg_type'] == 5:
                    side = int(msg.split("side:")[1].split(" ")[0])
                    sidemsg = "买入" if side == 1 else "卖出"
                    content = f"账户{Acc} {code} {codename} {sidemsg}成交"
                    Vol = ""
                    level = "warning"
                # 手动买入拒绝
                elif data['msg_type'] == 37:
                    content = f"账户{Acc} {code} {codename} 手动买入拒绝"
                    Vol = ""
                    level = "error"
                # 资金不足
                elif data['msg_type'] == 38:
                    Market = int(msg.split("Market=")[1].split(",")[0])
                    marketmsg = "深圳" if Market == 2 else "上海"
                    Avail = msg.split("Useable=")[1]
                    content = f"账户{Acc} {marketmsg} 可用资金不足, 当前可用为{Avail}"
                    Vol = ""
                    level = "error"

                
                msg_id = str(uuid.uuid4())
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                msg_list.append({
                    "id": msg_id,
                    "content": content,
                    "level": level,
                    "played": False,
                    "timestamp": timestamp,
                    "raw_code": code,  # 新增：传递原始6位编码（用于语音处理）
                    "raw_vol": Vol     # 新增：传递原始数量（用于语音处理）
                })
        except Exception as e:
            continue
    
    Locat += len(list_data)
    return msg_list, Locat


def UpdateMsg(client):
    global MsgList
    locat = 0
    now = datetime.now()
    Today = now.strftime("%Y%m%d")
    
    while True:
        current_time = datetime.now()
        current_date = current_time.strftime("%Y%m%d")
        
        if Today != current_date:
            MsgList = []
            locat = 0
            Today = current_date
        else:
            new_messages, locat = GetRedisMsg(client, locat)
            for new_msg in new_messages:
                if not any(msg['id'] == new_msg['id'] for msg in MsgList):
                    MsgList.append(new_msg)
        
        if len(MsgList) > 1000:
            MsgList = MsgList[-500:]

        time.sleep(5)


_config = './config.ini'
redis_sec = 'redis-47'
# redis_sec = 'redis_test'
client_r_47 = RedisLogin(_config, redis_sec)

# 连接到 120-MongoDB
mongo_sec = 'mongo-47'
client_47 = MongoLogin(_config, mongo_sec)

basename   = "Stock_Info"
tablename  = "StockFactor"
SymbolDict = GetSymbolDict(client_47, basename, tablename)


threads = [threading.Thread(target=UpdateMsg, args=(client_r_47,))]
for thread in threads:
    thread.daemon = True
    thread.start()

@app.route('/')
def index():
    print(len(MsgList))
    return render_template('SoundTest.html')

@app.route('/get_messages')
def get_messages():
    return jsonify(MsgList)

if __name__ == '__main__':
    app.run(debug=True)