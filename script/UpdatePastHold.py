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


def GetNameDict(client):
    namedict = {}
    Table = client["REM_Cloud"]["CustomList"]

    for data in Table.find():
        namedict[data["acc_no"]] = {"name": data["name"], "acc": data["acc_id"]}
    
    if "1600001039" not in namedict.keys():
        namedict["1600001039"] = {"name": "UST", "acc": 96}

    return namedict


def UpdatePastHold(client_120, client_47, NameDict: dict):
    HoldDict = {}
    Table_3 = client_120["REM_Cloud"]["totalposition"]

    for data in Table_3.find():
        if data['init_vol'] <= 0:
            continue
        AccNo = data["account_no"] if len(data["account_no"]) < 14 else data['account_no'][:-2]
        if AccNo in NameDict.keys():
            Name  = NameDict[AccNo]["name"]
            AccId = NameDict[AccNo]["acc"]
        else:
            Name  = AccNo
            AccId = int(AccNo)
        if AccNo not in HoldDict.keys():
            HoldDict[AccNo] = {"Name": Name, "acc_no": AccNo, "acc_id": AccId, "HoldDict": {data['code']: data["init_vol"]}}
        else:
            HoldDict[AccNo]["HoldDict"][data['code']] = data['init_vol']

    Table_2 = client_47["UST_Cloud"]["totalposition"]

    for data in Table_2.find():
        if data['init_vol'] <= 0:
            continue
        # 构造用户名
        AccNo = data["account_no"] if len(data["account_no"]) < 14 else data['account_no'][:-2]
        if AccNo in NameDict.keys():
            Name = NameDict[AccNo]["name"]
            AccId = NameDict[AccNo]["acc"]
        else:
            Name = AccNo
            AccId = int(AccNo)
        # 添加昨持仓
        if AccNo not in HoldDict.keys():
            HoldDict[AccNo] = {"Name": Name, "acc_no": AccNo, "acc_id": AccId, "HoldList": [{data['code']: data["init_vol"]}]}
        else:
            HoldDict[AccNo]["HoldList"].append({data['code']: data['init_vol']})
        
    return HoldDict


def ToPastHold(client, HoldDict: dict):
    Table = client["REM_Cloud"]["PastHold"]

    HoldList = list(HoldDict.values())

    if Table.estimated_document_count() > 0:
        Table.delete_many({})
    Table.insert_many(HoldList)


def main():
    # 登陆120mongo
    _config = './script/config.ini'
    sec_120 = 'mongo-120'
    client_120 = MongoLogin(_config, sec_120)
    sec_47 = 'mongo-47'
    client_47  = MongoLogin(_config, sec_47)

    NameDict = GetNameDict(client_120)

    HoldDict = UpdatePastHold(client_120, client_47, NameDict)

    ToPastHold(client_120, HoldDict)


if __name__ == '__main__':
    main()

