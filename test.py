from pymongo import MongoClient as mc
import configparser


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
    # 登陆47mongo
    _config = './config.ini'
    sec_120 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_120)

    FilterUptimeDict = {
        '600190':{"code": '600190', 'codename': "退锦港", "uptimes": 15, 'time': 135710, 'last_pr': 53.53},
        '600201':{"code": '600201', 'codename': "生物股份", "uptimes": 3, 'time': 135710, 'last_pr': 18.98},
        '603617':{"code": '603617', 'codename': "君禾股份", "uptimes": 7, 'time': 135710, 'last_pr': 4.30},
        '603809':{"code": '603809', 'codename': "豪能股份", "uptimes": 5, 'time': 135710, 'last_pr': 4.30},
        '605255':{"code": '605255', 'codename': "天普股份", "uptimes": 3, 'time': 135710, 'last_pr': 4.30},
        '002394':{"code": '002394', 'codename': "连发股份", "uptimes": 3, 'time': 135710, 'last_pr': 1.75},
    }

    # 向数据库写入涨停次数
    Table = client_47['Stock_Info']['StockFactor']

    for key, value in FilterUptimeDict.items():
        if key[0] == '6':
            Key = int('1' + key)
        else:
            Key = int('2' + key)
        
        update = {"$set": {"UplimitTime": value['uptimes']}}
        Table.update_one({"_id": Key}, update)


if __name__ == '__main__':
    main()