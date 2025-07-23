from pymongo import MongoClient
import configparser
from datetime import datetime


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


def main():
    # 配置MongoDB连接
    # _config = './config.ini'
    # sec_17 = 'mongo-17'
    # ClientLocal = MongoLogin(_config, sec_17)
    data = {}
    data['code'] = '600021'

    market = 1 if data['code'][0] == '6' else 2

    print(market)


if __name__ == '__main__':
    main()