from pymongo import MongoClient as mc
from datetime import datetime
import configparser
import time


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


def is_decrease(lst):
    if len(lst) < 3:
        return False
    Is_dec = all(x >= y for x, y in zip(lst, lst[1:]))
    return Is_dec


def GetJHBuy2(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    now = datetime.now()
    _Cache = datetime(now.year, now.month, now.day,  9, 18, 29)

    VolUpDict = {}
    # 当满足条件的list超长时,取最新的十次(90s)
    for data in table.find():
        if data['data_time'] >= _Cache:
            print(data['code'], data['data_time'], _Cache)
        if is_decrease(data['b1vol_arr']):
            VolUpDict[data['code']] = [data['code'], round(data['b1amt'], 2), data['b1vol_arr'][-10:]]

    return VolUpDict


def GetUplimitSnapShot(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    dict_data = {}
    for data in table.find():
        key = data['code'] + str(data['uplimit_time']).zfill(6)
        dict_data[key] = data['vol_list']

    return dict_data


def GetSendOrd(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    UsrOrdList = []
    for data in table.find({"side": 1}):
        UsrOrdList.append(data)

    return UsrOrdList


def GetRank(OrdList: list):
    Rank_List   = []
    UST_OrdDict = {}
    REM_OrdDict = {}
    LC_OrdDict  = {}

    UST_ACC = '1600001039'
    REM_ACC = '02709900326501'
    LC_ACC  = '10708888'
    test_symbol = ['000001', '600000']

    for item in OrdList:
        if len(item['account_no']) <= 0 or 'buy_times' not in item.keys() or 'seq' not in item.keys():
            continue
        if 'Idx' in item.keys() and item['Idx'] != 0:
            continue
        if item['code'] in test_symbol:
            continue
        key = item['code'] + str(item['buy_times'])
        if item['account_no'] == UST_ACC:
            UST_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == REM_ACC:
            REM_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == LC_ACC:
            LC_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]

    print(len(UST_OrdDict), len(REM_OrdDict), len(LC_OrdDict))

    for key, value in REM_OrdDict.items():
        print(key, value)

    for key, value in UST_OrdDict.items():
        _key = key[0:6] + '-' + value[0]
        UST_Seq = value[1]
        if UST_Seq == 0:
            continue
        # 添加rem参数
        if key in REM_OrdDict.keys():
            REM_Seq = REM_OrdDict[key][1]
        else:
            REM_Seq = 0

        # 添加lc参数
        if key in LC_OrdDict.keys():
            LC_Seq = LC_OrdDict[key][1]
        else:
            LC_Seq = 0

        # 如果仅一家报单
        if REM_Seq == 0 and LC_Seq == 0:
            continue
        # 构造value
        _value = {'ust': UST_Seq, 'rem': REM_Seq, "lc": LC_Seq}
        Rank_List.append({_key : _value})

    # for item in Rank_List:
    #     print(item)


def main():
    # 登陆120mongo
    _config = './config.ini'
    sec_120 = 'mongo-120'
    client_120 = MongoLogin(_config, sec_120)

    sec_47 = 'mongo_local'
    client_47  = MongoLogin(_config, sec_47)
    
    # 获取集合买二数据
    basename  = 'Stock_Info'
    tablename = 'CallauctionUplimitStock'
    VolUpDict = GetJHBuy2(client_47, basename, tablename)

    # 获取各股涨停瞬间数据
    basename  = 'UST_Cloud'
    tablename = 'uplimit_snapshot'
    # SnapShotDict = GetUplimitSnapShot(client_47, basename, tablename)

    # 获取用户报单数据
    basename  = 'UST_Cloud'
    tablename = 'userorder' 
    # OrdList = GetSendOrd(client_47, basename, tablename)

    # Rank = GetRank(OrdList)


if __name__ == '__main__':
    main()




