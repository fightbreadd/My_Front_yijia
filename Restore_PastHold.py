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


def Get_PastHold(client, basename, tablename):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    HoldDict = {}
    for data in table.find():
        if data['init_vol'] == 0:
            continue
        # 修改acc_no
        if len(data['account_no']) >= 14:
            key = data['account_no'][:-2]
        else:
            key = data['account_no']
        # 构造昨仓dict
        if key in HoldDict.keys():
            HoldDict[key].append([data['code'], data['init_vol'], 0])
        else:
            HoldDict[key] = [[data['code'], data['init_vol'], 0]]

    return HoldDict


def Restore_PastHold(client, basename, tablename, HoldDict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    updated_count = 0
    deltet_count  = 0
    for doc in table.find():
        if doc['acc_no'] in HoldDict.keys():
            HoldList = HoldDict[doc['acc_no']]

            result = table.update_one(
                        {"_id": doc["_id"]},
                        {"$set": {"hold_list": HoldList}}
                    )
            if result.modified_count == 1:
                updated_count += 1
        else:
            HoldList = []
            result = table.update_one(
                        {"_id": doc["_id"]},
                        {"$set": {"hold_list": HoldList}}
                    )
            if result.modified_count == 1:
                deltet_count += 1

    print("Update {} and Delete {} user's position".format(updated_count, deltet_count))


def main():
    # 登陆120mongo
    _config = './MongoDB/config.ini'
    sec_120 = 'mongo'
    client_120 = MongoLogin(_config, sec_120)

    sec_8 = 'mongo_8'
    client_8 = MongoLogin(_config, sec_120)

    basename    = 'REM_Cloud'
    tablename   = 'totalposition'
    Customtable = 'CustomList'
    # 获取昨仓数据
    HoldDict = Get_PastHold(client_8, basename, tablename)

    Restore_PastHold(client_120, basename, Customtable, HoldDict)


if __name__ == '__main__':
    main()
