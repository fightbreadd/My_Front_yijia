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


def GetPosData(client_8, client_bj, client_120):
    basename    = 'REM_Cloud'
    tablename   = 'userposition'
    PosList = []
    Id_Set = set()
    db_8    = client_8.get_database(basename)
    table_8 = db_8.get_collection(tablename)

    for data in table_8.find():
        PosList.append(data)
        Id_Set.add(data['_id'])

    db_bj    = client_bj.get_database(basename)
    table_bj = db_bj.get_collection(tablename)

    for data in table_bj.find():
        if data['_id'] not in Id_Set:
            PosList.append(data)
            Id_Set.add(data['_id'])

    db_120    = client_120.get_database(basename)
    table_120 = db_120.get_collection(tablename)

    for data in table_120.find():
        if data['_id'] not in Id_Set:
            PosList.append(data)

    return PosList


def GetSendList(table):
    TestSymbolList = ['000001', '600000']
    data_list = []
    sell_list = []
    # 方向为买入
    for data in table.find():
        # 剔除测试订单
        if data['code'] in TestSymbolList:
            continue
        # 剔除acc_no不正确的订单
        if len(data['account_no']) <= 0:
            continue
        OrdTime = data['order_time'].strftime('%H%M%S')
        if data['side'] == 1:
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
        else:
            sell_list.append({"code": data['code'], 'account_no': data['account_no'], 'state': data['order_state'],
                              'local_id': data['order_id'], 'order_time': int(OrdTime), 'vol': data['trade_vol']})


    return data_list, sell_list


def GetSendOrd(client_8, client_bj, client_120, client_47):
    basename    = 'REM_Cloud'
    tablename   = 'userorder'
    SendOrdList = []
    
    # 获取120服务器报单数据
    tb_120 = client_120.get_database(basename).get_collection(tablename)
    SendList_120, SellList_120 = GetSendList(tb_120)    

    # 获取8服务器报单数据
    tb_8   = client_8.get_database(basename).get_collection(tablename)
    SendList_8, SellList_8 = GetSendList(tb_8)    

    # 获取bj服务器报单数据
    tb_bj  = client_bj.get_database(basename).get_collection(tablename)
    SendList_bj, SellList_bj = GetSendList(tb_bj)   
    
    # 获取47服务器报单数据
    basename    = 'UST_Cloud'
    tablename   = 'userorder'
    tb_47  = client_47.get_database(basename).get_collection(tablename)
    SendList_47, SellList_47 = GetSendList(tb_47)   

    SendOrdList = SendList_120 + SendList_8 + SendList_bj + SendList_47
    SellOrdList = SellList_120 + SellList_8 + SellList_bj + SellList_47
 
    return SendOrdList, SellOrdList
    

def UpdateListData(client, basename: str, tablename: str, ListData: list):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    table.delete_many({})
    
    table.insert_many(ListData)
    now = datetime.now()
    print("{} Insert {} data to {} - {}".format(now, len(ListData), basename, tablename))


def UpDateAllHold(client_8, client_bj, client_120):
    # 获取各服务器持仓数据
    pos_all = GetPosData(client_8, client_bj, client_120)

    if len(pos_all) > 0:
        # 向120服务器写出所有持仓数据
        basename  = 'REM_Cloud'
        tablename = 'totalposition'
        UpdateListData(client_120, basename, tablename, pos_all)
    else:
        pass


def UpDateOrdSend(client_8, client_bj, client_120, client_47):
    # 获取各服务器报单数据
    OrdSend_All, SellAll = GetSendOrd(client_8, client_bj, client_120, client_47)

    if len(OrdSend_All) > 0:
        # 向120服务器写出所有报单数据
        basename  = 'REM_Cloud'
        tablename = 'totalSendOrd'
        UpdateListData(client_120, basename, tablename, OrdSend_All)
    
    if len(SellAll) > 0:
        # 向120服务器写出所有卖单数据
        basename  = 'REM_Cloud'
        tablename = 'totalSellOrd'
        UpdateListData(client_120, basename, tablename, SellAll)


# 删除持仓前,将今仓写入昨仓
def To_YestodayPos(client, basename: str, tablename: str, Customtable: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    PosDict = {}
    updated_count = 0
    delete_count = 0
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
            
    Lsttb = db.get_collection(Customtable)
    for doc in Lsttb.find():
        if doc['acc_no'] in PosDict.keys():
            HoldList = PosDict[doc['acc_no']]

            result = Lsttb.update_one(
                        {"_id": doc["_id"]},
                        {"$set": {"hold_list": HoldList}}
                    )
            if result.modified_count == 1:
                updated_count += 1
        else:
            HoldList = []
            result = Lsttb.update_one(
                        {"_id": doc["_id"]},
                        {"$set": {"hold_list": HoldList}}
                    )
            if result.modified_count == 1:
                delete_count += 1
    
    print("{} Update {} and Delete {} user's position".format(datetime.now().strftime("%H%M%S"), updated_count, delete_count))


# 每天清除报单
def Clear_UsrData(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    # 判断数据表是否存在
    if table.estimated_document_count() > 0:
        table.delete_many({})
        print("delete data in {}-{}".format(basename, tablename))
    else:
        print("{}-{} not exsit or no data".format(basename, tablename))


def main():
    # 登陆120mongo
    _config = './MongoDB/config.ini'
    sec_120 = 'mongo'
    client_120 = MongoLogin(_config, sec_120)

    sec_8  = 'mongo_8'
    sec_bj = 'mongo_bj'
    sec_47 = 'mongo_47'
    client_8   = MongoLogin(_config, sec_8)
    client_bj  = MongoLogin(_config, sec_bj)
    client_47  = MongoLogin(_config, sec_47)

    now = datetime.now()
    _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
    _close = datetime(now.year, now.month, now.day, 17, 35)        # 设置收盘时间
    _end   = datetime(now.year, now.month, now.day, 23, 30)

    while now < _end:
        UpDateAllHold(client_8, client_bj, client_120)

        UpDateOrdSend(client_8, client_bj, client_120, client_47)
        
        now = datetime.now()
        if now > _start and now < _close:
            time.sleep(20)
        else:
            time.sleep(60)

    # 程序结束后清除当天报单
    basename    = 'REM_Cloud'
    tablename   = 'totalposition'
    Customtable = 'CustomList'
    # 将今仓写入昨仓(A5)后删除
    To_YestodayPos(client_120, basename, tablename, Customtable)
    Clear_UsrData(client_120, basename, tablename)
    tablename = 'totalSendOrd'
    Clear_UsrData(client_120, basename, tablename)
    tablename = 'totalSellOrd'
    Clear_UsrData(client_120, basename, tablename)


if __name__ == '__main__':
    main()
