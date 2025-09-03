from pymongo import MongoClient
import configparser
from datetime import datetime
import sys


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


def main():
    if len(sys.argv) > 1:
        Date = sys.argv[1]
    else:
        Date = datetime.now().strftime("%Y%m%d")

    # 登陆120/47mongo
    _config = './script/config.ini'
    sec_17 = 'mongo-17'
    client_17 = MongoLogin(_config, sec_17)

    sec_120 = 'mongo-120'
    client_120 = MongoLogin(_config, sec_120)

    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    # SourcTB = client_47['Stock_Info']['JHBuy2List']
    SourcTB = client_120['REM_Cloud']['totalSellOrd']
    BaseTB  = client_17[Date]['totalSellOrd']
    # BaseTB = client_120['REM_Record'][Date]
    
    DataList = []
    for data in SourcTB.find():
        DataList.append(data)

    if BaseTB.estimated_document_count() > 0:
        BaseTB.delete_many({})
    BaseTB.insert_many(DataList)


if __name__ == '__main__':
    main()