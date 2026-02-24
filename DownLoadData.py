# 该脚本用于盘后将当日数据留存数据库
# from pymongo import MongoClient as mc
from pymongo import MongoClient
from datetime import datetime
import configparser
import redis
import json


# 用户策略字典
USRSTR_DICT = {
    "B#1#"  : "集合竞价",
    "B#2#"  : "破板回封",
    "B#3#"  : "压单扫板",
    "B#4#"  : "买一量",
    "B#5#"  : "手动买入",
    "B#6#"  : "定时定量跟价",
    "B#7#"  : "定时定比例跟价",
    "B#8#"  : "一键涨停买",
    "B#9#"  : "条件单",
    "B#10#" : "跌停买",
    "B#11#" : "快慢单",
}


def NanoWithoutNs_to_HHMMSS(Nano):
    nanoseconds = Nano * 1000000000
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    formatted_time = dt.strftime('%H:%M:%S')
    return formatted_time


def NanoWithoutNs_to_HHMMSSINT(Nano):
    nanoseconds = Nano * 1000000000
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    formatted_time = dt.strftime('%H%M%S')
    return int(formatted_time)


def NanoWithoutNs_to_DateTime(Nano):
    nanoseconds = Nano * 1000000000
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    formatted_time = dt.strftime('%Y-%m-%d %H:%M:%S')
    return formatted_time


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


def GetNameDict(Table):
    Acc_Dict = {}
    NameDict = {}
    for data in Table.find():
        NameDict[data['acc_no']] = {'acc_id': data['acc_id'], 'name': data['name']}
        Acc_Dict[data['acc_id']] = data['name']

    if "1600001039" not in NameDict.keys():
        NameDict["1600001039"] = {'acc_id': 96, 'name': 'UST'}
        Acc_Dict[96] = 'UST'
    
    if "10708888" not in NameDict.keys():
        NameDict["10708888"] = {'acc_id': 98, 'name': 'LC'}
        Acc_Dict[98] = 'LC'

    return Acc_Dict, NameDict



def GetBoardStreamData(client, StreamKey: str, BoardDict: dict, NameDict: dict, AccNameDict: dict):
    '''
        查询Stream数据
    '''
    read_data  = client.xread({StreamKey: 0})
    TestSymbol = ["000001", "600000"]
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
                HoldKey  = str(AccID) + "_" + Code
                InitVol  = int(Value["init_vol"])                                                                   # 初始持仓
                TradeVol = max(InitVol - int(Value["sellable_vol"]) - int(Value["frozen_vol"]), 0)                  # 剩余昨仓
                CurVol   = int(Value["cur_vol"]) - int(Value["sellable_vol"]) - int(Value["frozen_vol"])            # 今仓值
                    
                # 构造昨仓
                if InitVol > 0:
                    if HoldKey not in BoardDict[msg_key]['PastHold'].keys():        
                        BoardDict[msg_key]['PastHold'][HoldKey] = {"user": UsrName, "code": Code, "vol": InitVol, 
                                                               "StartTime": 0, "EndTime": 0, "TradeVol": 0}
                    else:
                        BoardDict[msg_key]['PastHold'][HoldKey]["TradeVol"] = TradeVol
                # 构造今仓
                if CurVol > 0:
                    BoardDict[msg_key]['Hold'][HoldKey] = {"acc_id": AccID, "code": Code, "vol": CurVol}

                # 剔除掉成交完成的今仓
                if HoldKey in BoardDict[msg_key]['Hold'].keys() and CurVol <= 0:
                    del BoardDict[msg_key]['Hold'][HoldKey]
            elif msg_key == b'order':
                AccID   = Value["acc_id"]
                AccNo   = Value["acc_no"][:-2] if len(Value["acc_no"]) >= 14 else Value["acc_no"]
                UsrName = NameDict[AccNo]['name'] if AccNo in NameDict.keys() else AccNo
                Code    = Value['code']
                Side    = Value['side']
                State   = Value['order_state']

                # 卖出
                if Side == 2:
                    SellKey = str(AccID) + "_" + Code
                    PastHoldDict = BoardDict[b'position']['PastHold']
                    if SellKey in PastHoldDict.keys() and Value["trade_vol"] > 0:
                        TradeTime = NanoWithoutNs_to_HHMMSS(Value["trade_time"])
                        # 没有卖出过:
                        if PastHoldDict[SellKey]["StartTime"] == 0:
                            PastHoldDict[SellKey]["StartTime"] = TradeTime
                        PastHoldDict[SellKey]["EndTime"] = TradeTime
                # 买入(剔除测试单,拒绝单)
                elif Side == 1 and Code not in TestSymbol and State != 8:
                    OrdTime = NanoWithoutNs_to_HHMMSSINT(Value["order_time"])
                    BuyKey = Code + "-" + str(OrdTime)
                    # 构造用户报单list,转化为手
                    if BuyKey in BoardDict[msg_key].keys() and UsrName in BoardDict[msg_key][BuyKey].keys():
                        BoardDict[msg_key][BuyKey][UsrName].append(int(Value["vol"]/100))
                    else:
                        BoardDict[msg_key][BuyKey] = {UsrName: [int(Value["vol"]/100)]}
                    
            # 用户启动策略
            elif msg_key == b'config':
                AccID   = Value["account_id"]
                if Value["strategy"] in USRSTR_DICT.keys() and Value["strategy_params"]["open"] == 1:
                    Time     = NanoWithoutNs_to_HHMMSSINT(Value["time"])
                    UsrName  = AccNameDict[AccID] if AccID in AccNameDict.keys() else AccID
                    Code     = Value["strategy_params"]["code"]
                    ConfKey  = str(AccID) + "_" + str(Time).zfill(6) + "_" + Code

                    if Value["strategy"] == "B#1#":
                        Conf = f'{Value["strategy_params"]["b2vol"]}万股'
                    elif Value["strategy"] == "B#4#" or Value["strategy"] == "B#2#":
                        Conf = f'{Value["strategy_params"]["b1vol"]}万股'
                    elif Value["strategy"] == "B#10#":
                        Conf = f'{Value["strategy_params"]["s1vol"]}万股'
                    elif Value["strategy"] == "B#3#" :
                        Conf = f'{Value["strategy_params"]["totalaskvol"]}万股'
                    elif Value["strategy"] == "B#11#":
                        Conf = f'{Value["strategy_params"]["b1vol_1"]}_{Value["strategy_params"]["b1vol_2"]}万股'
                    elif Value["strategy"] == "B#6#" or Value["strategy"] == "B#7#":
                        Conf = f'{Value["strategy_params"]["price"]}'
                    elif Value["strategy"] == "B#9#":
                        Conf = f'{Value["strategy_params"]["op"]}_{Value["strategy_params"]["price"]}'
                    else:
                        Conf = ""

                    Msg = USRSTR_DICT[Value["strategy"]] + Conf
                    BoardDict[msg_key][ConfKey] = {"_id": ConfKey, "acc_id": AccID, "code": Code, "msg": Msg, "name": UsrName, 
                                                   "time": NanoWithoutNs_to_DateTime(Value["time"])}
            # 用户报单明细
            elif msg_key == b'log':
                # if 'stg_cat' in Value.keys() and Value['stg_cat'] == 1:
                #     print(Value)
                pass
            elif msg_key in BoardDict.keys():
                # print(msg_id, json.loads(msg_data[msg_key].decode('utf-8')))
                pass
            else:
                continue
        except UnicodeDecodeError as err:
            print("UnicodeDecodeError:{}".format(err))
            continue
        except json.JSONDecodeError as errjson:
            print("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue

    return BoardDict


# 构造昨仓数据
def UpDatePastHold(RedisDict: dict, SourseTB, SellTB, TargetTB, NameDict: dict):
    FinalDict = {}
    try:
        # 获取昨仓
        for data in SourseTB.find():
            for Code, Vol in data['HoldDict'].items():
                Key  = str(data["acc_id"]) + "_" + Code
                Name = NameDict[data["acc_no"]]["name"] if data["acc_no"] in NameDict.keys() else data["acc_no"]

                FinalDict[Key] = {'user': Name, "code": Code, "vol": Vol, "StartTime": 0, "EndTime": 0, "TradeVol": 0}

        # 构造卖出队列
        for data in SellTB.find():
            AccNo = data["account_no"] if len(data["account_no"]) < 14 else data["account_no"][:-2]
            if AccNo not in NameDict.keys():
                continue
            Key = str(NameDict[AccNo]["acc_id"]) + "_" + data['code']
            if Key not in FinalDict.keys():
                continue
            if FinalDict[Key]["StartTime"] == 0:
                FinalDict[Key]["StartTime"] = data["order_time"]
            FinalDict[Key]["EndTime"] = data["order_time"]
            FinalDict[Key]["TradeVol"] += data["vol"]

        # 加入redis信息
        for key, value in RedisDict.items():
            FinalDict[key] = value

        FinalList = list(FinalDict.values())
        FinalList = sorted(FinalList, key=lambda x: x['user'])

        if TargetTB.estimated_document_count() > 0:
            TargetTB.delete_many({})

        TargetTB.insert_many(FinalList)

        return True, ""
    except Exception as err:
        print(err)
        return False, err
    

# 构造今仓数据
def UpDateHold(RedisDict: dict, SourseTB, TargetTB):
    FinalDict = {}
    try:
        for data in SourseTB.find():
            Vol  = data['cur_vol'] - data['sellable_vol'] - data['frozen_vol']
            if Vol > 0:
                Key  = str(data['account_id']) + "_" + data["code"]
                FinalDict[Key] = {"acc_id": data["account_id"], "code": data["code"], "vol": Vol}

        for key, value in RedisDict.items():
            if key not in FinalDict.keys():
                FinalDict[key] = value

        FinalList = list(FinalDict.values())
        FinalList = sorted(FinalList, key=lambda x: x['acc_id'])

        if TargetTB.estimated_document_count() > 0:
            TargetTB.delete_many({})

        TargetTB.insert_many(FinalList)
            
        return True, ""
    except Exception as err:
        return False, err


# 构造全体用户策略
def UpDateStrOrd(RedisDict: dict, SourseTB, TargetTB):
    FinalDict = {}
    try:
        for data in SourseTB.find():
            FinalDict[data["_id"]] = data

        for key, value in RedisDict.items():
            if key not in FinalDict.keys():
                FinalDict[key] = value

        FinalList = list(FinalDict.values())
        FinalList = sorted(FinalList, key=lambda x: x['time'])

        if TargetTB.estimated_document_count() > 0:
            TargetTB.delete_many({})

        TargetTB.insert_many(FinalList)

        return True, ""
    except Exception as err:
        return False, err


def CopyDataBase(SourceTB, db, TBName: str):
    try:
        DataList = []
        for doc in SourceTB.find():
            DataList.append(doc)

        Table = db[TBName]
        if Table.estimated_document_count() > 0:
            Table.delete_many({})
        
        Table.insert_many(DataList)
        return True, ''
    except Exception as err:
        return False, err
    

def Upper20Close(SymbolList, SourceTB, db):
    SymbolDict = {}
    for data in SymbolList.find():
        if data['max_close_20'] > 0:
            SymbolDict[data['symbol']] = data['max_close_20']
    
    DataList = []
    # 检索价格表
    for data in SourceTB.find():
        if data['code'] in SymbolDict.keys():
            if data['last_pr'] > SymbolDict[data['code']]:
                prefix = '1' if data['code'].startswith('6') else '2'
                _id = int(prefix + data['code'])
                DataList.append({'_id': _id, 
                                 'code': data['code'], 
                                 'max_close_20': SymbolDict[data['code']], 
                                 'last_pr': data['last_pr'],
                                 }
                                )
    
    Table = db['Upper20Close']
    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    if len(DataList) > 0:
        Table.insert_many(DataList)


'''
    下载当天mongo源的数据
    client_17   本地数据库
    client_47   47数据库
'''
def DownLoadMongoData(Mclient_17, Mclient_47, Rclient_47, Today):
    '''
        源表
    '''
    CustomListTB = Mclient_47['Front_Info']['CustomList']                  # 用户列表
    PastHoldTB   = Mclient_47['Front_Info']['PastHold']                    # 昨仓表
    HoldTB       = Mclient_47['Front_Info']['totalposition']               # 今仓表
    UsrStrTB     = Mclient_47['Front_Info']['Usr_Str_Code']                # 用户策略统计表
    TotalOrd     = Mclient_47['Front_Info']['totalSendOrd']                # 用户报单统计表
    TotalSellTB  = Mclient_47['Front_Info']['totalSellOrd']                # 用户卖单统计表
    MonitorCode  = Mclient_47['Front_Info']['MonitorCode']                 # 策略信号
    EagData      = Mclient_47['Front_Info']["GT_Data"]
    
    SymbolList   = Mclient_47['Stock_Info']['StockFactor']                 # 股票列表+20日收
    JHBuy2       = Mclient_47['Stock_Info']['CallauctionUplimitStock']     # 集合买二表
    JHBuy2List   = Mclient_47['Stock_Info']['JHBuy2List']
    
    TickLevel    = Mclient_47['UST_Cloud']['ticklevel']
    UserOrd2     = Mclient_47['UST_Cloud']['userorder']                    # 2期用户报单表(Rank)
    SnapShot     = Mclient_47['UST_Cloud']['uplimit_snapshot']             # 涨停切片
    
    '''
        直接复制的源表和目标列表对应字典
    '''
    SourceTBDict = {'CustomList':                   CustomListTB,
                    'totalSendOrd':                 TotalOrd,
                    'totalSellOrd':                 TotalSellTB,
                    'StockFactor':                  SymbolList,
                    'CallauctionUplimitStock':      JHBuy2, 
                    'JHBuy2List':                   JHBuy2List,
                    'userorder':                    UserOrd2,
                    'uplimit_snapshot':             SnapShot,
                    'EagData':                      EagData,
                    'MonitorCode':                  MonitorCode,
                    }
    

    # 初始化存储表格
    BoardData         = {
        b'config'     : {},
        b'log'        : [], 
        b'position'   : {"PastHold": {}, "Hold": {}},
        b'asset'      : [],
        b'order'      : {},
    }

    # 错误信息
    err_msg = ''

    # 指定dbname
    Today = datetime.now().strftime("%Y%m%d")
    db = Mclient_17[Today]

    # 加工表(加入redis数据)
    # 1.获取Redis数据
    AccNameDict, NameDict = GetNameDict(CustomListTB)
    BoardData
    StreamName = "pp_data"
    BoardData  = GetBoardStreamData(Rclient_47, StreamName, BoardData, NameDict, AccNameDict)

    # 1.合并昨持仓
    PastHoldRet, PastHoldErrMsg = UpDatePastHold(BoardData[b'position']["PastHold"], PastHoldTB, TotalSellTB, db['PastHold'], NameDict)
    if not PastHoldRet:
        err_msg += f"Update {UsrStrTB} Err, msg = {PastHoldErrMsg}"

    # 2.合并今持仓
    HoldRet, HoldErrMsg = UpDateHold(BoardData[b'position']["Hold"], HoldTB, db['totalposition'])
    if not HoldRet:
        err_msg += f"Update {UsrStrTB} Err, msg = {HoldErrMsg}"

    # 3.合并用户启动策略
    UsrStrRet, UsrStrErrMsg = UpDateStrOrd(BoardData[b'config'], UsrStrTB, db['Usr_Str_Code'])
    if not UsrStrRet:
        err_msg += f"Update {UsrStrTB} Err, msg = {UsrStrErrMsg}"

    # 4.合并报单

    # 复制表
    for key, value in SourceTBDict.items():
        ret, errmsg = CopyDataBase(value, db, key)
        if not ret:
            print("Copy {} Err, msg = {}".format(key, errmsg))
            err_msg += "Copy {} Err, msg = {}".format(key, errmsg)
            continue

    # 计算当前20日收高
    Upper20Close(SymbolList, TickLevel, db)

    print("{} Copy {} database Finish".format(Today, len(SourceTBDict)))

    return err_msg


def InsertOrdMsg(Table, client, ListName: str):
    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    # 错误信息
    err_msg = ''
    
    # 获取msg
    list_data = client.lrange(ListName, 0, -1)
    parsed_data = []
    # 逐条解析JSON格式的数据，并添加异常处理
    for item in list_data:
        try:
            parsed_data.append(json.loads(item))
        except json.JSONDecodeError as e:
            err_msg += e
            continue
    DataList = []
    for data in parsed_data:
        DataList.append(data)

    Table.insert_many(DataList)

    return err_msg


# 向redis写出上传代码表结果->微信
def To_Redis(Rclient, ListName: str, msg: str, err_list: list):
    
    # {"msg_type": 2, "context": "error market code:300518 ", "msg_id": -1, "origin_msg_id": 0, "account_id": 9, "code":"300518", "strategy":0, "notf_id": 35, "time": "2024-08-19 11:12:54", "market": "SH"}
    _time = datetime.now()
    _msg = "\"msg_type\":{},\"context\":\"{}\",\"msg_id\":{},\"origin_msg_id\":{},\"account_id\":{},\"market\":\"{}\",\"time\":\"{}\"".format(98, msg, -1, 0, 0, 'SZ&SH', _time)
    _msg = "{" + _msg + "}"
    Rclient.rpush(ListName, _msg)

    TotalLen = 0
    for item in err_list:
        TotalLen += len(item)
    if TotalLen <= 0:
        return
    for items in err_list:
        _err = "\"msg_type\":{},\"context\":\"{}\",\"msg_id\":{},\"origin_msg_id\":{},\"account_id\":{},\"market\":\"{}\",\"time\":\"{}\"".format(98, items, -1, 0, 0, 'SZ&SH', _time)
        _err = "{" + _err + "}"
        Rclient.rpush(ListName, _err)


'''
client_17 为 mongo_client
client_120和client_47 为 redis_client
'''
def DownLoadRedisData(client_17, client_47):
    # 指定table
    Today = datetime.now().strftime("%Y%m%d")
    Table_2 = client_17[Today]['OrdMsg_2']
    Table_3 = client_17[Today]['OrdMsg_3']

    err_msg = ''
    err_msg += InsertOrdMsg(Table_2, client_47, "StgLog")
    err_msg += InsertOrdMsg(Table_3, client_47, "StgLog_3")

    return err_msg


def main():
    _config    = './config.ini'
    # 登陆47mongo
    sec_47     = 'mongo-47'
    Mclient_47 = MongoLogin(_config, sec_47)

    # 登陆本地mongo
    sec_17     = 'mongo-17'
    Mclient_17 = MongoLogin(_config, sec_17)

    # 登陆120redis/47redis
    r_sec_47   = 'redis-47'
    Rclient_47 = RedisLogin(_config, r_sec_47)

    Today = datetime.now().strftime("%Y%m%d")
    db = Mclient_17[Today]

    err_mongod = DownLoadMongoData(Mclient_17, Mclient_47, Rclient_47, Today)
    err_redis  = DownLoadRedisData(Mclient_17, Rclient_47)
    err_redis  = ""

    err_list = [err_mongod, err_redis]

    stats = db.command('dbStats')

    def _bytes_to_human(bytes_size):
        if bytes_size is None:
            return "N/A"
        
        units = ['B', 'KB', 'MB', 'GB', 'TB']
        unit_index = 0
        
        while bytes_size >= 1024 and unit_index < len(units) - 1:
            bytes_size /= 1024
            unit_index += 1
        
        return f"{bytes_size:.2f} {units[unit_index]}"
        
    # 提取大小信息
    size_info = {
        'db_name': stats.get('db'),
        'data_size_bytes': stats.get('dataSize'),
        'storage_size_bytes': stats.get('storageSize'),
        'index_size_bytes': stats.get('indexSize'),
        'total_size_bytes': stats.get('totalSize'),
        'collections': stats.get('collections'),
        'objects': stats.get('objects')
    }

    size_info['data_size'] = _bytes_to_human(size_info['data_size_bytes'])
    size_info['storage_size'] = _bytes_to_human(size_info['storage_size_bytes'])
    size_info['index_size'] = _bytes_to_human(size_info['index_size_bytes'])
    size_info['total_size'] = _bytes_to_human(size_info['total_size_bytes'])

    if size_info:
        msg = f"今日 {Today} 历史数据 {db} 下载完毕, 共下载 {size_info['collections']} 个集合, 总大小为 {size_info['total_size']}"
        print(msg)
        # print(f"数据库 '{db}' 的大小信息:")
        # print(f"数据大小: {size_info['data_size']}")
        # print(f"存储大小: {size_info['storage_size']}")
        # print(f"索引大小: {size_info['index_size']}")
        # print(f"总大小: {size_info['total_size']}")
        # print(f"集合数量: {size_info['collections']}")
        # print(f"文档数量: {size_info['objects']}")
    else:
        msg = "今日 {} 历史数据下载出错".format(Today)
        print(msg)

    # 登陆redis向redis写出结果
    ListName = 'systemlog'
    To_Redis(Rclient_47, ListName, msg, err_list)


if __name__ == '__main__':
    main()