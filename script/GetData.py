from pymongo import MongoClient
import configparser
import sys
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


def GetData(client, datestr: str):
    # db    = client[datestr]
    Table = client["REM_Cloud"]["CustomList"]

    # print(db.list_collection_names())
    for data in Table.find():
        print(data)
    
    # Table.delete_many({})
    # Table.insert_many(data_list)
    
    # PastHold = {}
    # for data in Table.find():
    #     AccNo = data['acc_no']
    #     HoldDict = {}
    #     for items in data["HoldList"]:
    #         for key, value in items.items():
    #             HoldDict[key] = value
    #     PastHold[AccNo] = {"Name": data["Name"], "acc_no": AccNo, "acc_id": data["acc_id"], "HoldDict": HoldDict}

    # Table.delete_many({})
    # Table.insert_many(list(PastHold.values()))


def main():
    if len(sys.argv) > 1:
        Date = sys.argv[1]
    else:
        Date = datetime.now().strftime("%Y%m%d")

    # 登陆120/47mongo
    _config = './script/config.ini'
    sec_120 = 'mongo-120'
    client_120 = MongoLogin(_config, sec_120)

    GetData(client_120, Date)


if __name__ == '__main__':
    main()