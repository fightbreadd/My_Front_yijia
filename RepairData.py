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


def GetNameDict(Table):
    Acc_Dict = {}
    NameDict = {}
    if "1600001039" not in NameDict.keys():
        NameDict["1600001039"] = {'acc_id': 96, 'name': 'UST'}
        Acc_Dict[96] = '1600001039'
    
    if "10708888" not in NameDict.keys():
        NameDict["10708888"] = {'acc_id': 98, 'name': 'LC'}
        Acc_Dict[98] = '10708888'

    for data in Table.find():
        NameDict[data['acc_no']] = {'acc_id': data['acc_id'], 'name': data['name']}
        Acc_Dict[data['acc_id']] = {'acc_no': data['acc_no'], 'name': data['name']}


    return Acc_Dict, NameDict


def RepairLocalID(client, Date: str, NameDict: dict):
    TableSource = client[Date]['OrdMsg_3']
    OrdDcit = {}
    for data in TableSource.find({'msg_type': 2}):
        market = 1 if data['code'][0] == '6' else 2
        Key = str(data['account_id']) + '_' + str(market) + '_' + str(data['local_id'])
        OrdDcit[Key] = data['exec_id']

    TableOrd = client[Date]['totalSendOrd']
    FindNum = 0
    DataList = []
    for data in TableOrd.find():
        if data['exec_id'] == 0:
            AccNo = data['account_no'][:-2] if len(data['account_no']) >= 14 else data['account_no']
            AccId = NameDict[AccNo]['acc_id']
            market = 1 if data['code'][0] == '6' else 2
            Key = str(AccId) + '_' + str(market) + '_' + str(data['local_id'])
            if Key in OrdDcit.keys():
                data['exec_id'] = OrdDcit[Key]
                FindNum += 1
    
        DataList.append(data)

    TableOrd.delete_many({})
    TableOrd.insert_many(DataList)

    print("Find {} Ord's exec_id".format(FindNum))


# yyyy-mm-dd hh:mm:ss 转yyyymmdd
def To_HHMMSS(TimeStr: str):
    Date  = TimeStr.split(" ")[0]
    Year  = Date.split("-")[0]
    Month = Date.split("-")[1]
    Day   = Date.split("-")[-1]

    return Year + Month + Day


def RepairUsrStrOrd(client_47, client_17, date: str, AccDict: dict):
    SourceTable = client_47['Stock_Info']['userconfig']

    query = {
        "$and": [
        {"strategy":  {"$eq": 1}},
        {"open":      {"$eq": 1}}
        ]
    }
    OrdList = []
    for data in SourceTable.find(query):
        LogDate = To_HHMMSS(data['send_time'])
        if LogDate == date:
            Name = AccDict[data['account_id']]['name']
            FindData = {'acc_id': data['account_id'], 'time': data['send_time'], 'name': Name, 'code': data['code']}
            OrdList.append(FindData)

    Table = client_17[date]['Usr_Str_Code']
    if Table.estimated_document_count() > 0:
        print("{} has Table {}, Stop Repair", date, Table)
        return
    Table.insert_many(OrdList)

    print("{} Get {} usr_ord_str".format(date, len(OrdList)))



def main():
    if len(sys.argv) > 1:
        Date = sys.argv[1]
    else:
        Date = datetime.now().strftime("%Y%m%d")

    # 登陆17/47mongo
    _config = './config.ini'
    sec_17 = 'mongo-17'
    client_17 = MongoLogin(_config, sec_17)

    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    # 获取acc_no/acc_id对照表
    AccDict, NameDict = GetNameDict(client_17[Date]['CustomList'])

    # 修复Local_id(3期)
    # RepairLocalID(client_17, Date, NameDict)

    # 修复Usr_Str_Ord
    RepairUsrStrOrd(client_47, client_17, Date, AccDict)


if __name__ == '__main__':
    main()