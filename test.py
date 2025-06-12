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


def To_YestodayPos(client, basename: str, tablename: str, Customtable: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    PosDict = {}
    updated_count = 0
    # 构造持仓
    for data in table.find():
        # cur_vol为0跳过
        if data['cur_vol'] == 0:
            continue
        # 修改acc_no
        if len(data['account_no']) >= 14:
            key = data['account_no'][:-2]
        else:
            key = data['account_no']
        # 构造昨仓dict
        if key in PosDict.keys():
            PosDict[key].append([data['code'], data['cur_vol'], 0])
        else:
            PosDict[key] = [[data['code'], data['cur_vol'], 0]]
    
    # 定位客户列表(昨仓)
    Lsttb = db.get_collection(Customtable)
    for doc in Lsttb.find({"acc_no": {"$in": list(PosDict.keys())}}):
        HoldList = PosDict[doc['acc_no']]

        result = Lsttb.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"hold_list": HoldList}}
                )
        if result.modified_count == 1:
            updated_count += 1
    
    print("Update {} user's position".format(updated_count))


def main():
    # 登陆120mongo
    _config = './config.ini'
    sec_120 = 'mongo-120'
    client_120 = MongoLogin(_config, sec_120)

    basename    = 'REM_Cloud'
    tablename   = 'totalposition'
    Customtable = 'CustomList'
    # 将今仓写入昨仓(A5)后删除
    To_YestodayPos(client_120, basename, tablename, Customtable)


if __name__ == '__main__':
    main()