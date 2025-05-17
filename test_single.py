from pymongo import MongoClient as mc
from datetime import datetime
import configparser
import redis
import json
from flask import Flask, render_template

app = Flask(__name__)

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

# 登陆MongoDB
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


def format_nanoseconds(nanoseconds):
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    ns = nanoseconds % 1000000000
    formatted_time = dt.strftime('%H:%M:%S')
    _time = formatted_time + '.' + str(ns).zfill(9)
    return _time


# 获取用户报单dict
def Get_UsrOrdMsg(client, basename: str, tablename: str, NameDict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    data_dict = {}
    test_list = ['000001', '600000']
    for data in table.find({"side": 1}):
        if data['code'] in test_list:
            continue
        key = str(data['account_id']) + '_' + str(data['order_id'])
        if len(data['account_no']) >= 14:
            acc_no = data['account_no'][:-2]
        else:
            acc_no = data['account_no']
        if acc_no in NameDict.keys():
            Name = NameDict[acc_no]
        else:
            Name = acc_no
        data_dict[key] = {"code": data['code'], "Name": "股票名称", "usr": Name, "local_id": data['order_id'], 'state': STATE_DICT[data['order_state']]}

    return data_dict


def GetUsrOrdMsg(client, NameDict: dict):
    # 获取用户报撤单数据
    basename  = "UST_Cloud"
    tablename = "userorder"
    OrdDict = Get_UsrOrdMsg(client, basename, tablename, NameDict)

    return OrdDict


def GetUpGradeMsg(client, OrdDict: dict):
    MsgDict = {}
    # 获取用户报撤单明细数据
    list_data = client.lrange('StgLog', 0, -1)
    # 逐条解析JSON格式的数据
    parsed_data = [json.loads(item) for item in list_data]
    
    # 输出解析后的数据查看结果
    for data in parsed_data:
        # 策略大类-买入
        if data['stg_cat'] == 1:
            key = str(data['account_id']) + '_' + str(data['exec_id'])
            if key in OrdDict.keys():
                MsgDict[key] = OrdDict[key]
                MsgDict[key]["stg_name"] = data['stg_name']
                MsgDict[key]['send_msg'] = "{},seq={},b1vol={}>{}".format(format_nanoseconds(data['msg']['ltime']), data['msg']['seq'], data['msg']['b1vol'], data['msg']['min_vol'])
                MsgDict[key]['clx_stg'] = "NULL"
        # 策略大类-撤单
        elif data['stg_cat'] == 3:
            key = str(data['account_id']) + '_' + str(data['exec_id'])
            if key in MsgDict.keys():
                MsgDict[key]['clx_stg'] = data['stg_name']

    return MsgDict


@app.route('/')
def main():
    NameDict = {}
    NameDict["1600001039"]    = "UST",
    NameDict["10708888"]      = "LC",
    NameDict["027099003265"]  = "苏劲"
    NameDict["027099003262"]  = "魏力"

    # 登陆47mongo
    _config = './config.ini'
    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    # 连接到redis
    redis_sec = 'redis-47'
    client_r = RedisLogin(_config, redis_sec)

    OrdDict = GetUsrOrdMsg(client_47, NameDict)
    # 获取订单详细数据
    OrdMsg = GetUpGradeMsg(client_r, OrdDict)


    # 提取所有 value 值（即字典中的数据项）
    data = list(OrdMsg.values())
    return render_template('index_test.html', data=data)


if __name__ == '__main__':
    app.run(debug=True)