from pymongo import MongoClient, UpdateOne
from datetime import datetime
import configparser
import redis
import json
import time


def PrintLog(context: str, flush=False):
    timestr = time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime())
    print(timestr, context, flush=flush)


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
    client  = MongoClient(uri)

    return client


# 登录redis
def RedisLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    db = conf.get(sec, "db_num")
    if conf.has_option(sec, "pwd"):
        pwd = conf.get(sec, "pwd")
        client = redis.Redis(host=server, port=port, db=db, password=pwd)
    else:
        use_ssl = conf.getint(sec, "use_ssl")
        if not use_ssl:
            client = redis.Redis(host=server, port=port, db=db)
            print("{}:{} db={}".format(server, port, db))
        else:
            # 定义证书文件路径
            ca_file = conf.get(sec, "cert_auth")
            cert_file = conf.get(sec, "cert")
            key_file = conf.get(sec, "key")
            
            # 连接到Redis服务器，指定SSL上下文和端口
            client = redis.Redis(host=server, port=port, db=db, ssl=True, ssl_cert_reqs='required', 
                                    ssl_ca_certs=ca_file, ssl_certfile=cert_file, ssl_keyfile=key_file)
            print("{}:{} db={} using ssl".format(server, port, db))

    return client


# yyyymmdd hh:mm:ss格式转hhmmss
def str2hhmmss(datetimestr: str):
    timestr = datetimestr.split(" ")[1]
    hh = timestr.split(":")[0]
    mm = timestr.split(":")[1]
    ss = timestr.split(":")[2]

    return hh + mm + ss


# 获取AccNo 和 FrontID对应字典
def GetNameDict(client):
    NameDict    = {}
    AccNameDict = {}
    Table = client["Front_Info"]["CustomList"]

    for data in Table.find():
        NameDict[data['acc_no']]    = {"name": data["name"], "acc": data['acc_id']}
        AccNameDict[data['acc_id']] = data["name"]

    if "1600001039" not in NameDict.keys():
        NameDict["1600001039"] = {"name": "UST", "acc": 96}

    AccNameDict[96] = "UST"

    return NameDict, AccNameDict


# 查询客户最新调用策略
def QueryUsrStr(client, locat: int, AccNameDict: dict):
    ListName = 'userconfig'
    StrList  = []
    list_data = client.lrange(ListName, locat, -1)
    for item in list_data:
        try:
            JsonData = json.loads(item)
            if JsonData['strategy'] == 1 and JsonData['open'] == 1:
                if JsonData['account_id'] in AccNameDict.keys():
                    Name = AccNameDict[JsonData['account_id']]
                else:
                    Name = JsonData['account_id']
                if JsonData['type'] == 5:
                    Msg = "手动买"
                elif JsonData['type'] == 4:
                    Msg = f"封单{JsonData['b1vol']}万股"
                elif JsonData['type'] == 3:
                    Msg = f"压单{JsonData['tradenum']}万股"
                else:
                    Msg = ""
                
                Time = str2hhmmss(JsonData['send_time'])
                Key = str(JsonData['account_id']) + "_" + Time + "_" + JsonData['code']
                StrList.append({'_id': Key, 'acc_id':JsonData['account_id'], 'time': JsonData['send_time'], 'name': Name, 'code': JsonData['code'], 'msg': Msg})
        except json.JSONDecodeError as errjson:
            PrintLog("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue
        except Exception as err:
            PrintLog("UnicodeDecodeError:{}".format(err))
            continue

    locat += len(list_data)
    return StrList, locat


# 向mongo数据库插入用户策略数据
def Insert_List(client, data_list: list):
    # 设定表
    Table = client["Front_Info"]["Usr_Str_Code"]
    # 存储批量操作的请求
    bulk_operations = []

    for item in data_list:
        # 确保每条数据都有_id字段（MongoDB的主键）
        if '_id' not in item:
            PrintLog(f"数据缺少_id字段,跳过该条数据: {item}")
            continue

        # 构造更新操作：
        # 1. filter：根据_id匹配数据
        # 2. update：使用$set更新所有字段，保留原有未指定的字段
        # 3. upsert：True表示不存在则插入，存在则更新
        bulk_operations.append(
            UpdateOne(
                filter={"_id": item["_id"]},  # 匹配条件：_id
                update={"$set": item},        # 更新内容：覆盖所有字段
                upsert=True                   # 不存在则插入，存在则更新
            )
        )

    # 执行批量操作（当有操作请求时）
    modified_num = 0
    if bulk_operations:
        try:
            result = Table.bulk_write(bulk_operations)
            # 统计更新/插入的总数：upserted_count(新增数) + modified_count(更新数)
            modified_num = result.upserted_count + result.modified_count
            PrintLog(f"批量更新/插入完成，共处理 {modified_num} 条用户策略数据")
        except Exception as e:
            PrintLog(f"批量操作失败，错误信息: {str(e)}")


def GetPosData(ClientDict: dict, HoldDict: dict, NameDict: dict):
    for key, client in ClientDict.items():
        if key != "47":
            Table = client["REM_Cloud"]["userposition"]
        else:
            # 2期持仓
            Table = client["UST_Cloud"]["userposition"]
        for data in Table.find():
            AccNo  = data["account_no"] if len(data["account_no"]) < 14 else data['account_no'][:-2]
            if AccNo not in NameDict.keys():
                continue
            market = '1' if data['code'][0] == '6' else '2'
            _id = int(str(NameDict[AccNo]["acc"]) + market + data["code"])
            # 重构_id和acc_id
            if "_id" in data.keys():
                data["_id"] = _id
            if "account_id" in data.keys():
                data["account_id"] = NameDict[AccNo]["acc"]
            HoldDict[_id] = data

    return HoldDict


def GetBoardData(client, StreamKey:str, NameDict: dict, HoldDict: dict):
    '''
        查询Stream数据
    '''
    read_data  = client.xread({StreamKey: 0})
    messages = read_data[0][1]
    for msg_id, msg_data in messages:
        try:
            msg_key = next(iter(msg_data.keys()))
            Value   = json.loads(msg_data[msg_key].decode('utf-8'))
            if msg_key == b'position':
                AccID    = Value["acc_id"]
                AccNo    = Value["acc_no"][:-2] if len(Value["acc_no"]) >= 14 else Value["acc_no"]
                UsrName  = NameDict[AccNo]['name'] if AccNo in NameDict.keys() else AccNo
                Code     = Value["code"]

                # 剔除今仓不足
                if Value["cur_vol"] <= 0:
                    continue
                    
                if AccNo not in HoldDict.keys():
                    HoldDict[AccNo] = {"Name": UsrName, "acc_no": AccNo, "acc_id": AccID, "HoldDict": {Code: Value["cur_vol"]}}
                else:
                    HoldDict[AccNo]["HoldDict"][Code] = Value["cur_vol"]

        except UnicodeDecodeError as err:
            print("UnicodeDecodeError:{}".format(err))
            continue
        except json.JSONDecodeError as errjson:
            print("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue

    return HoldDict


def ToPastHold(Mclient, Rclient, namedict: dict, HoldDict: dict):
    PastHold = {}

    # 本系统中pasthold
    for key, value in HoldDict.items():
        if value['cur_vol'] > 0:
            AccNo = value["account_no"] if len(value["account_no"]) < 14 else value["account_no"][:-2]
            if AccNo in namedict.keys():
                Name  = namedict[AccNo]["name"]
                AccId = namedict[AccNo]["acc"]
            else:
                Name  = AccNo
                AccId = int(AccNo)
            
            if value['cur_vol'] <=  0:
                continue

            if AccNo not in PastHold.keys():
                PastHold[AccNo] = {"Name": Name, "acc_no": AccNo, "acc_id": AccId, "HoldDict": {value['code']: value["cur_vol"]}}
            else:
                PastHold[AccNo]["HoldDict"][value["code"]] = value["cur_vol"]

    # 获取redis系统中pasthold
    StreamKey = "pp_data"
    PastHold = GetBoardData(Rclient, StreamKey, namedict, PastHold)

    if len(PastHold) <= 0:
        return

    Table = Mclient["Front_Info"]["PastHold"]
    # 判断数据表是否存在
    if Table.estimated_document_count() > 0:
        Table.delete_many({})
    Table.insert_many(list(PastHold.values()))


def GetSendList(table):
    TestSymbolList = ['000001', '600000']
    data_list = []
    sell_list = []
    for data in table.find():
        # 剔除测试订单
        if data['code'] in TestSymbolList:
            continue
        # 剔除acc_no不正确的订单
        if len(data['account_no']) <= 0:
            continue
        OrdTime = data['order_time'].strftime('%H:%M:%S')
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
                            'state': data['order_state'], 'order_time': OrdTime, 'local_id': data['order_id'], 'vol': data['vol']})
        else:
            sell_list.append({"code": data['code'], 'account_no': data['account_no'], 'state': data['order_state'],
                              'local_id': data['order_id'], 'order_time': OrdTime, 'vol': data['trade_vol']})


    return data_list, sell_list


def GetSendOrd(client_8, client_47):
    basename    = 'REM_Cloud'
    tablename   = 'userorder'
    SendOrdList = []

    # 获取8服务器报单数据
    tb_8   = client_8.get_database(basename).get_collection(tablename)
    SendList_8, SellList_8 = GetSendList(tb_8)    

    # 获取bj服务器报单数据
    # tb_bj  = client_bj.get_database(basename).get_collection(tablename)
    # SendList_bj, SellList_bj = GetSendList(tb_bj)   
    
    # 获取47服务器报单数据
    basename    = 'UST_Cloud'
    tablename   = 'userorder'
    tb_47  = client_47.get_database(basename).get_collection(tablename)
    SendList_47, SellList_47 = GetSendList(tb_47)   

    SendOrdList = SendList_8 + SendList_47
    SellOrdList = SellList_8 + SellList_47
 
    return SendOrdList, SellOrdList
    

def UpdateListData(client, basename: str, tablename: str, ListData: list):
    if len(ListData) < 0:
        return
    
    Table = client[basename][tablename]
    if Table.estimated_document_count() > 0:
        Table.delete_many({})
    Table.insert_many(ListData)

    now = datetime.now()
    print(f"{now} Insert {len(ListData)} data into {client} - {basename} - {tablename}")


def UpDateAllHold(ClientDict: dict, HoldDict: dict, NameDict: dict):
    # 获取各服务器持仓数据
    HoldDict = GetPosData(ClientDict, HoldDict, NameDict)

    # 向47服务器写出所有持仓数据
    basename  = "Front_Info"
    tablename = "totalposition"
    HoldList = list(HoldDict.values())
    UpdateListData(ClientDict["47"], basename, tablename, HoldList)

    return HoldDict


def UpDateOrdSend(client_8, client_47):
    # 获取各服务器报单数据
    OrdSend_All, SellAll = GetSendOrd(client_8, client_47)

    if len(OrdSend_All) > 0:
        # 向47服务器写出所有报单数据
        basename  = 'Front_Info'
        tablename = 'totalSendOrd'
        UpdateListData(client_47, basename, tablename, OrdSend_All)
    
    if len(SellAll) > 0:
        # 向47服务器写出所有卖单数据
        basename  = 'Front_Info'
        tablename = 'totalSellOrd'
        UpdateListData(client_47, basename, tablename, SellAll)


# 每天清除报单
def Clear_UsrData(client, basename: str, TableList: list):
    for item in TableList:
        Table = client[basename][item]

        # 判断数据表是否存在
        if Table.estimated_document_count() > 0:
            Table.delete_many({})
            print("delete data in {}-{}".format(basename, item))
        else:
            print("{}-{} not exsit or no data".format(basename, item))


def main():
    # 登陆mongod
    _config = './MongoDB/config.ini'
    Msec_8  = 'mongo_8'
    # Msec_bj  = 'mongo_bj'
    Rsec_47 = 'mongo_47'

    Mclient_8  = MongoLogin(_config, Msec_8)
    # Mclient_bj = MongoLogin(_config, Msec_bj)
    Mclient_47 = MongoLogin(_config, Rsec_47)

    # 登录redis
    Rsec_8     = 'redis-8'
    Rclient_8  = RedisLogin(_config, Rsec_8)

    NameDict, AccNameDict = GetNameDict(Mclient_47)
    HoldDict    = {}
    MClientDict = {
        "8"   : Mclient_8,
        # "bj"  : Mclient_bj,
        "47" : Mclient_47,
    }

    # 读取老中台用户策略
    locat_8  = 0
    locat_bj = 0

    now = datetime.now()
    _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
    _close = datetime(now.year, now.month, now.day, 17, 35)        # 设置收盘时间
    _end   = datetime(now.year, now.month, now.day, 22, 45)

    while now < _end:
        # 获取3期老中台策略启动信号
        list_data_8, locat_8 = QueryUsrStr(Rclient_8, locat_8, AccNameDict)
        # list_data_bj,  locat_bj  = QueryUsrStr(Rclient_bj, locat_bj, AccNameDict)
        list_data_bj = []
        list_data = list_data_8 + list_data_bj

        # 向mongoDB中插入所有策略数据
        if len(list_data) > 0:
            Insert_List(Mclient_47, list_data)

        # 获取所有持仓数据
        HoldDict = UpDateAllHold(MClientDict, HoldDict, NameDict)

        # 获取所有报单数据
        UpDateOrdSend(Mclient_8, Mclient_47)
        
        now = datetime.now()
        if now > _start and now < _close:
            time.sleep(20)
        else:
            time.sleep(60)
    

    Rsec_47    = "redis-47"
    Rclient_47 = RedisLogin(_config, Rsec_47)

    # 程序结束后将今持仓写入昨持仓表
    ToPastHold(Mclient_47, Rclient_47, NameDict, HoldDict)
    # 程序结束后清除当天报单
    basename  = 'Front_Info'
    TableList = ['totalposition', 'totalSendOrd', 'totalSellOrd', 'GT_Data', 'Usr_Str_Code']
    # 删除昨数据
    Clear_UsrData(Mclient_47, basename, TableList)


if __name__ == '__main__':
    main()
