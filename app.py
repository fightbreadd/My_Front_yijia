from flask import Flask, render_template, jsonify
from pymongo import MongoClient as mc
from datetime import datetime
import threading
import configparser
import redis
import time
import json
import queue

'''
    定义全局变量
'''
Hold_Interval             = 20                                    # 盘中今仓的更新间隔
UsrOrd_Interval           = 3                                     # 盘中用户策略启动查询间隔
Ord_Interval_Ahead        = 5                                     # 盘前获取用户可撤单的间隔
Ord_Interval_Ing          = 1.5                                   # 盘中获取用户可撤单的间隔
JH_Buy2_Interval          = 3                                     # 集合买二量期间更新频率
LastPr_Interval           = 10                                    # 查询当前价格的间隔
NotTrade_Interval         = 60                                    # 不在交易时间的更新间隔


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


# 登录redis
def RedisLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    db = conf.get(sec, "db_num")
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


def GetSymbolDict(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    SymbolDict = {}
    for data in table.find():
        SymbolDict[data['symbol']] = [data['name'], data['max_close_20']]

    return SymbolDict


def GetNameDict(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    NameDict = {}
    for data in table.find():
        NameDict[data['acc_no']] = data['name']

    if '1600001039' not in NameDict.keys():
        NameDict['1600001039'] = "UST"
    
    if '10708888' not in NameDict.keys():
        NameDict['10708888'] = "LC"

    if '02709900326501' not in NameDict.keys():
        NameDict['02709900326501'] = "REM"

    return NameDict


# 获取rem昨仓(120-CustomList)
def GetPastHoldRem(client, basename: str, tablename: str, SymbolDict: dict):
    db = client.get_database(basename)                  # 指定base
    table = db.get_collection(tablename)                # 指定表

    hold_list = []
    for data in table.find():
        for items in data['hold_list']:
            if items[0] in SymbolDict.keys():
                CodeName = SymbolDict[items[0]][0]
            else:
                CodeName = items[0]
            hold_list.append({'user': data['name'], 'code':items[0], 'codename': CodeName, 'vol': items[1]})

    return hold_list


# 获取ust昨仓(47-pos_cost)
def GetPastHoldUst(client, basename: str, tablename: str, SymbolDict: dict):
    db = client.get_database(basename)                  # 指定base
    table = db.get_collection(tablename)                # 指定表

    hold_list = []
    # 设置查询条件
    qurey = {
                "$or": [
                {"account_id": 6},
                {"account_id": 8}
                ]
            }
    # 对列表进行查询
    for data in table.find(qurey):
        # 匹配代码名称
        if data['code'] in SymbolDict.keys():
            CodeName = SymbolDict[data['code']][0]
        else:
            CodeName = data['code']
        # 匹配用户名称
        if data['account_id'] == 6:
            Name = "UST"
        else:
            Name = "LC"
        # 构造持仓list
        hold_list.append({'user': Name, 'code':data['code'], 'codename': CodeName, 'vol': data['cur_vol']})
        hold_list = sorted(hold_list, key=lambda x: x['user'])

    return hold_list


# 获取今仓
def GetHold_Today(client, basename: str, tablename: str, NameDict: dict, SymbolDict: dict):
    db = client.get_database(basename)                  # 指定base
    table = db.get_collection(tablename)                # 指定表

    hold_list = []
    # 设置查询条件,cur_vol大于sellable为今仓
    query = {"$expr": {"$gt": ["$cur_vol", "$sellable_vol"]}}
    for data in table.find(query):
        acc_no = data['account_no'][:-2]
        if acc_no in NameDict.keys():
            Name = NameDict[acc_no]
        else:
            Name = acc_no
        # 匹配代码名称
        if data['code'] in SymbolDict.keys():
            CodeName = SymbolDict[data['code']][0]
        else:
            CodeName = data['code']
        
        # 计算今仓数量
        Vol = data['cur_vol'] - data['sellable_vol']
        # 构造持仓list
        hold_list.append({'user': Name, 'code':data['code'], 'codename': CodeName, 'vol': Vol})
        hold_list = sorted(hold_list, key=lambda x: x['user'], reverse=True)

    return hold_list


# 获取客户启动策略列表
def Get_UsrBuyStrCode(client, basename: str, tablename: str, SymbolDict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    data_list = []
    for data in table.find():
        Usr    = data['name']
        Time   = data['time'].split(' ')[1]
        Symbol = data['code']
        if Symbol in SymbolDict.keys():
            SymbolName = SymbolDict[Symbol][0]
        else:
            SymbolName = Symbol
        data_list.append({"user": Usr, "time": Time, "symbol": Symbol, "codename": SymbolName})

    data_list = sorted(data_list, key=lambda x: x['time'])
    
    return data_list


def Get_Upper20Close(client, basename, tablename, SymbolDict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    data_list = []
    MIN_Price = 0.00005
    for data in table.find():
        # 剔除688
        if data['code'][0] == '6' and data['code'][1] == '8':
            continue
        if data['code'] in SymbolDict.keys():
            if data['last_pr'] > SymbolDict[data['code']][1] - MIN_Price:
                Name    = SymbolDict[data['code']][0]
                # 剔除ST股票
                if "ST" in Name:
                    continue
                Close20 = SymbolDict[data['code']][1]
                data_list.append({"code": data['code'], "codename": Name, "close20": Close20, "Lastpr": data['last_pr']})

    return data_list


def is_decrease(lst):
    # 判断是否大于3次刷新并满足递减条件
    if len(lst) < 3:
        return False
    Is_dec = all(x > y for x, y in zip(lst, lst[1:]))
    return Is_dec


def Get_JHBuy2Up(client, basename: str, tablename: str, SymbolDict: dict, _Cache, Cache_Dict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    data_list = []
    # 当满足条件的list超长时,取最新的十次(90s)
    for data in table.find():
        if is_decrease(data['b1vol_arr']):
            if data['code'] in SymbolDict.keys():
                Name = SymbolDict[data['code']][0]
            else:
                Name = data['code']
            # 当更新时间超过_Cache时间(9:18:30),则将满足条件的数据存入缓存
            if data['data_time'] >= _Cache:
                Cache_Dict['code'] = {'code': data['code'], 'codename': Name, 'time': int(data['data_time'].strftime("%H%M%S")),
                                      'buy2vol': data['b1vol_arr'][-10:], 'buy2amt': round(data['b1amt'] / 10000, 4),
                                      'Is_Rise': True}

            data_list.append({'code': data['code'], 'codename': Name, 'time': int(data['data_time'].strftime("%H%M%S")),
                              'buy2vol': data['b1vol_arr'][-10:], 'buy2amt': round(data['b1amt'] / 10000, 4),
                              'Is_Rise': True})
        else:
            # 当不满足递增条件时,将上升标志取消
            if data['code'] in Cache_Dict.keys():
                Cache_Dict['code']['Is_Rise'] = False

    # 将缓存队列中不满足条件的code放入list
    for key, value in Cache_Dict.items():
        if value['Is_Rise'] == False:
            data_list.append(value)
            
    return data_list, Cache_Dict


def GetUsrOrdDict(ord_list: list, NameDict: dict):
    OrdDict = {}
    Test_CodeList = ['000001', '600000']
    for item in ord_list:
        if len(item['account_no']) == 0:
            continue
        if item['code'] in Test_CodeList:
            continue
        if item['account_no'] in NameDict.keys():
            Name = NameDict[item['account_no']]
        else:
            Name = item['account_no']
        key = item['code']
        # key = item['code'] + '-' + item['order_time'].strftime("%H%M%S")
        if key not in OrdDict.keys():
            # 如果当前code不在字典中(新增股票)
            OrdDict[key] = {Name: [item['vol']]}
        else:
            # 如果当前code在字典中,校验当前用户是否在二级字典中
            if Name not in OrdDict[key].keys():
                OrdDict[key][Name] = [item['vol']]
            else:
                OrdDict[key][Name].append(item['vol'])
                
    # 去重
    for key, value in OrdDict.items():
        for _key, _value in value.items():
            _value = list(set(_value))
            OrdDict[key][_key] = _value

    return OrdDict
    

def GetUplimitSnapShot(client, basename: str, tablename: str, ord_dict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    dict_data = {}
    for data in table.find():
        # 如果存在报单
        if data['code'] in ord_dict.keys():
            key = data['code'] + '-' + str(data['uplimit_time']).zfill(6)
            dict_data[key] = [data['vol_list'], ord_dict[data['code']]]

    return dict_data


def GetUsrSendOrdList(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    data_list = []
    for data in table.find({"side": 1}):
        data_list.append(data)

    return data_list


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

    # print(len(UST_OrdDict), len(REM_OrdDict), len(LC_OrdDict))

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
            
    return Rank_List


def GetSendOrd(client, basename: str, tablename: str, NameDict: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    data_dict = {}
    # for data in table.find():
    #     if data['code'] in data_dict.keys():
    #         data['']
    #     else:
    #         data['code'] = {data[]}
    return data_dict



# 获取ust可撤单数据-47
def GetSendOrdUst(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)
    
    NameDict = {
        6: 'UST',
        7: 'SJ',
        8: 'LC',
        9: 'WYY'
    }

    send_dic = {}
    query = {
        "cancelable_order_num":{'$gt': 0},
        "side": 1
        }
    test_list = ['000001', '600000']
    for data in table.find(query):
        if data['code'] in test_list:
            continue
        # 获取name
        if data['account_id'] not in NameDict.keys():
            Name = data['account_id']
        else:
            Name = NameDict[data['account_id']]
        # 获取报单数量set
        OrdSet = set(data['order_list'])
        if data['code'] not in send_dic.keys():
            send_dic[data['code']] = {Name: OrdSet}
        else:
            send_dic[data['code']][Name] = OrdSet

    return send_dic


# 获取rem可撤单数据-120
def GetSendOrdREM(client, basename: str, tablename: str, NameDict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    OrdDict = {}
    query = { 
        'cancelable': True,
        'side': 1
        }
    for data in table.find(query):
        test_list = ['000001', '600000']
        if data['code'] in test_list:
            continue
        acc_no = data['account_no'][:-2]
        if acc_no in NameDict.keys():
            Name = NameDict[acc_no]
        else:
            Name = acc_no
        key = Name + data['code']
        if key not in OrdDict.keys():
            OrdDict[key] = [int(data['vol'] / 100)]
        else:
            OrdDict[key].append(int(data['vol'] / 100))

    send_dic = {}
    for key, value in OrdDict.items():
        _key = key[-6:]
        if _key not in send_dic.keys():
            send_dic[_key] = {key[:-6]:set(value)}
        else:
            send_dic[_key][key[:-6]] = set(value)

    return send_dic


# 获取redis行情数据
def Get_Redis_Hq(client, Code_Set: set, stream_name: str, KeyName: str):
    # 从stream的起始位置读取数据
    stream = client.xrange(stream_name, count=200)

    # 定义传出msg_dic
    msg_dic = {}
    # 记录找到的数量
    code_num = 0
    # 处理数据
    for filed in stream:
        data = filed[1]
        try:
            # 将bytes对象转为字符串
            data_str = data[b'message'].decode('utf-8')
            # 将字符串转为字典
            data_dic = json.loads(data_str)
            code = data_dic['code']
            order_num = data_dic['totalordernum']
            vol_list = data_dic[KeyName]
            if code in Code_Set and order_num > 0:
                code_num += 1
                msg_dic[data_dic['code']] = vol_list
        except:
            continue
    
    # 打印找到的数据
    # print("{} find num={} in Set {}".format(stream_name, code_num, Code_Set))

    return msg_dic


# 获取昨仓
def GetPastHold():
    # 获取用户昨持仓,并将acc_no和name记入内存
    # 120 昨持仓
    basename  = "REM_Cloud"
    tablename = "CustomList"
    PastHoldUst = []
    PastHoldRem = GetPastHoldRem(client_120, basename, tablename, SymbolDict)
    
    # 47 昨持仓
    # basename  = "UST_Cloud"
    # tablename = "pos_cost"
    # PastHoldUst = GetPastHoldUst(client_47, basename, tablename, SymbolDict)
    past_hold = PastHoldRem + PastHoldUst

    return past_hold


def GetHold():
    # 120 今持仓
    basename  = "REM_Cloud"
    tablename = "totalposition"
    HoldUst = []
    HoldREM = GetHold_Today(client_120, basename, tablename, NameDict, SymbolDict)

    # 47  今持仓
    # basename  = "UST_Cloud"
    # tablename = "userposition"
    # HoldUst = GetHold_Today(client_47, basename, tablename, NameDict, SymbolDict)
    # 用户今持仓
    hold = HoldREM + HoldUst

    return hold


def GetUsrBuyStr():
    # 获取客户启动策略
    basename  = "REM_Cloud"
    tablename = "Usr_Str_Code"
    Buy_StrCode = Get_UsrBuyStrCode(client_120, basename, tablename, SymbolDict)

    return Buy_StrCode
    

def GetUpper20Close():
    # 获取盘中价格高于20日收盘价高
    basename  = "REM_Cloud"
    tablename = "ticklevel"

    Upper20 = Get_Upper20Close(client_120, basename, tablename, SymbolDict)
    return Upper20


def GetJHBuy2(_Cache, Cache_dict: dict):
    # 获取集合买二量递增
    basename  = 'Stock_Info'
    tablename = 'CallauctionUplimitStock'

    VolUpList, Cache_dict = Get_JHBuy2Up(client_47, basename, tablename, SymbolDict, _Cache, Cache_dict)

    # for item in VolUpList:
    #     print(item)

    # for key, value in Cache_dict.items():
    #     print(key, value)

    return VolUpList, Cache_dict


def GetSendDict():
    # 获取客户报单的dict
    basename  = 'REM_Cloud'
    tablename = 'totalSendOrd'

    SendDict = GetSendOrd(client_120, basename, tablename, NameDict)
    return SendDict


def GetSnapShot(ordlist_2):
    # 获取涨停瞬间数据
    basename  = 'UST_Cloud'
    tablename = 'uplimit_snapshot'
    ord_dict = GetUsrOrdDict(ordlist_2, NameDict)
    SnapShotDict = GetUplimitSnapShot(client_47, basename, tablename, ord_dict)

    return SnapShotDict


def GetUsrSendOrd():
    # 获取2期用户报单数据
    basename  = 'UST_Cloud'
    tablename = 'userorder'
    SendOrdList = GetUsrSendOrdList(client_47, basename, tablename)

    return SendOrdList


# 获取当前可撤单
def GetUsrOrd():
    # 120 可撤订单列表
    BaseName  = 'REM_Cloud'
    TableName = 'userorder'
    SendREM = GetSendOrdREM(client_120, BaseName, TableName, NameDict)

    # 47 可撤订单列表
    BaseName  = 'UST_Cloud'
    TableName = 'userorder_stat'
    SendUst = GetSendOrdUst(client_47, BaseName, TableName)

    # 使用字典推导式合并
    # 若两个dic存在相同key,则value合并
    OrdDict = {k: {**SendREM[k], **SendUst[k]} if k in SendREM and k in SendUst else SendREM.get(k, {}) | SendUst.get(k, {}) for k in set(SendREM) | set(SendUst)}

    return OrdDict


# 获取全部已报单set
def GetOrdSet(_dict: dict):
    code_set = set()
    for key in _dict:
        code_set.add(key)

    return code_set


# 获取50档/全息队列行情
def GetRedisMsg(CodeSet: set):
    # 深圳行情
    stream_name = "SZticksnap"
    KeyName = 'vol_list'
    List50dic = Get_Redis_Hq(client_r, CodeSet, stream_name, KeyName)
    stream_name = "SZtickstream"
    KeyName = 'vol_list'
    ListQxdic = Get_Redis_Hq(client_r, CodeSet, stream_name, KeyName)

    return List50dic, ListQxdic


# # 模拟Rank
# Rank = [
#     {"002436-093541": {"ust":3356256, 'rem': 3356248, "lc":3356259}},
#     {"002622-102135": {"ust":8356211, 'rem': 8356261, "lc":8356235}}
# ]


# 创建 Flask 应用实例
app = Flask(__name__)

'''
    初始化各个数据,数据结构如下
    用户列表         -> dict {acc_no: name} 
    昨仓数据         -> list [
                            {'user'     : Name          -> str, 
                             'code'     : code          -> str, 
                             'codename' : CodeName      -> str
                             'vol'      : vol           -> int}
                            ]
    今仓数据         -> list 结构同昨仓数据
    用户启动策略数据  -> list [
                            {"user"      : Usr          -> str,
                             "time"      : Time         -> str, 
                             "symbol"    : Symbol       -> str, 
                             "codename"  : SymbolName   -> str}
                            ]
    主要信息数据     -> dict {code: {"name":      CodeName      -> str,
                                   "qx_list":    ListQx        -> list[2000],
                                   "list50":     List50        -> list[50],
                                   "data_dict":  {user: list}  -> dict,
                                   "ord_list" :                -> list(由set转) 
                                   }
                            }
    高于20日收       -> list [
                            { "code"     : code         -> str
                              "codename" : Name         -> str
                              "close20"  : price        -> double
                              "Lastpr"   : Price        -> double}
                            ]
    集合买二量递增   -> list [
                            {"code"      : code         -> str
                              "codename" : Name         -> str
                              "buy2vol"  : [vol]        -> list
                              "buy2amt"  : Amt          -> Double}
                            ]
    涨停瞬间数据     ->  dict {code + uplimit_time: vol_list }

    用户报单数据     ->  list(pymongo读取)

    用户排名数据     ->  list[
                             {"key": code + time         -> str
                              "value":{"ust": seq_1,     -> int
                                       "rem": seq_2,
                                       "lc" : seq_3} 
                                      }
                            ]
'''
NameDict        = {}
Past_Hold       = []
Current_Hold    = []
User_StrOrd     = []
MainMsg         = {}
Upper20Close    = {}
JHBuy2up        = {}
UplimitSnapShot = {}
UsrOrdList      = []
Rank            = []

# 创建共享队列
shared_queue = queue.Queue()



'''
    程序启动后
    设置登陆参数配置
    加载当天股票列表/匹配历史数据
    SymbolDict   -> {
                    code: [Name, Last20High]        -> list
                    }                               -> dict
'''

# 连接到 120-MongoDB
_config = './config.ini'
mongo_sec = 'mongo-120'
client_120 = MongoLogin(_config, mongo_sec)

# 连接到 47-MongoDB
mongo_sec = 'mongo-47'
client_47 = MongoLogin(_config, mongo_sec)

# 连接到redis
redis_sec = 'redis-47'
client_r = RedisLogin(_config, redis_sec)

# 初始化股票列表/20日收高以及用户name
basename   = "Stock_Info"
tablename  = "StockFactor"
SymbolDict = GetSymbolDict(client_47, basename, tablename)
basename   = "REM_Cloud"
tablename  = "CustomList"
NameDict   = GetNameDict(client_120, basename, tablename)



'''
    开始更新数据 更新频率如下
    1.昨持仓         -> 启动时更新\每天盘前更新
    2.今持仓         -> 启动时更新
                     -> 交易时间每10s更新一次
                     -> 非交易时间 盘前1min一次 盘后30min一次
    3.用户启动策略   -> 启动时更新
                     -> 交易时间每10s更新一次
                     -> 非交易时间 盘前1min一次 盘后30min一次
    4.主要数据       -> 启动时更新,当len(code_set)>0时再更新其他数据
                     -> code_set交易时间每3s更新一次
                     -> 非交易时间 盘前1min一次 盘后30min一次
                     -> 当len(code_set)>0时,其他数据盘中1.5s更新一次
    5.高于20日收高   -> 启动时更新
                     -> 盘中10s更新一次
                     -> 非盘中60s 更新一次
    6.集合买二量     -> 启动更新
                     -> 集合竞价期间10s更新一次
                     -> 非集合竞价期间60s更新一次
    7.涨停瞬间数据   -> 60s 更新一次(非紧急)

'''              

# 更新昨仓数据
def update_past_hold():
    global Past_Hold
    # 初始化查询昨仓时间2000.12.01 
    LastQueryPastHoldDate = datetime(year=2000,month=12,day=1).strftime("%Y%m%d")          
    now = datetime.now()
    while True:
        # 运行时获取当前日期
        Today = datetime.now().strftime("%Y%m%d")
        # 启动时获取一次
        Past_Hold = GetPastHold()
        # 持续运行
        if Today != LastQueryPastHoldDate:
            # 更新查询日期并发起一次查询
            LastQueryPastHoldDate = Today
            Past_Hold = GetPastHold()

        _start = datetime(now.year, now.month, now.day, 9,  15)         # 设置交易时间
        _end   = datetime(now.year, now.month, now.day, 15, 35)
        if now > _start and now < _end:
            time.sleep(120)
        else:
            time.sleep(30 * 60)

        now = datetime.now()


# 更新今仓数据
def update_hold():
    global Current_Hold
    # 获取当前时间
    now = datetime.now()
    while True:
        Current_Hold = GetHold()
        _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
        _end   = datetime(now.year, now.month, now.day, 17, 35)

        # 判断是否在交易时间
        if now > _start and now < _end:
            time.sleep(Hold_Interval)
        else:
            time.sleep(NotTrade_Interval)    

        now = datetime.now()


# 更新用户启动策略
def update_UsrOrd():
    global User_StrOrd
    # 获取当前时间
    now = datetime.now()
    User_StrOrd = []
    _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
    _end   = datetime(now.year, now.month, now.day, 17, 35)
    while True:
        User_StrOrd = GetUsrBuyStr()
        # 判断是否在交易时间
        if now > _start and now < _end:
            time.sleep(UsrOrd_Interval)
        else:
            time.sleep(NotTrade_Interval)    

        now = datetime.now()


def Update_MainMsg():
    global CodeSet
    global MainMsg
    # 获取当前时间
    now = datetime.now()
    _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
    _end   = datetime(now.year, now.month, now.day, 17, 35)
    while True:
        # 获取已报单dict(为字典的字典)
        SendDict = GetUsrOrd()
        if len(SendDict) == 0:
            # 如果没有已报单
            CodeSet = set()
            MainMsg ={}
            if now < _start:
                time.sleep(Ord_Interval_Ahead)
            elif now < _end:
                time.sleep(Ord_Interval_Ing)
            else:
                time.sleep(NotTrade_Interval)
            
            # 休眠后再次发起查询
            SendDict = GetUsrOrd()
            # 更新时间,继续进入循环
            now = datetime.now()
            continue
        else:
            # 如果当前已存在可撤单
            # 构建可撤单set
            CodeSet = GetOrdSet(SendDict)
            # 获取50档/全息数据的dict
            List50_Dic, ListQx_Dic = GetRedisMsg(CodeSet)

            # 为每个 code 生成对应的数据
            for code in CodeSet:
                # 构造自己报单的set
                ord_set = set()
                for key, value in SendDict[code].items():
                    ord_set.update(value)
                # 股票名称
                if code in SymbolDict.keys():
                    CodeName = SymbolDict[code][0]
                else:
                    CodeName = code
                # 50档队列
                if code in List50_Dic.keys():
                    List50 = List50_Dic[code]
                else:
                    List50 = [] 
                # 全息队列
                if code in ListQx_Dic.keys():
                    ListQx = ListQx_Dic[code]
                else:
                    ListQx = []
                # ListQx = [1,2,3,4,5,6,7]
                # List50 = [1,2,3,4,5]
                # 构造数据
                MainMsg[code] = {
                        "name"      : CodeName,
                        "qx_list"   : ListQx,
                        "list50"    : List50,
                        "data_dict" : SendDict[code],
                        "ord_list"  : list(ord_set)
                    }
        
        # 判断是否在交易时间
        if now < _start:
            time.sleep(Ord_Interval_Ahead)
        elif now < _end:
            time.sleep(Ord_Interval_Ing)
        else:
            time.sleep(NotTrade_Interval)  

        now = datetime.now()


# 更新高于20日收盘高价价股票
def update_upper20close():
    global Upper20Close
    # 获取当前时间
    now = datetime.now()
    Upper20Close = {}
    _start = datetime(now.year, now.month, now.day, 9,  15)        # 设置交易时间
    _end   = datetime(now.year, now.month, now.day, 17, 35)
    
    while True:
        Upper20Close = GetUpper20Close()
        # 判断是否在交易时间
        if now > _start and now < _end:
            time.sleep(LastPr_Interval)
        else:
            time.sleep(NotTrade_Interval)

        now = datetime.now()


# 更新集合买二价递增股票
def update_jhbuy2():
    global JHBuy2up
    # 获取当前时间
    now = datetime.now()
    JHBuy2up = []
    After_Cache_Dict = {}
    _start   = datetime(now.year, now.month, now.day,  9, 12)        # 设置交易时间
    _end     = datetime(now.year, now.month, now.day,  9, 35)

    _Cache   = datetime(now.year, now.month, now.day,  9, 18, 29)    # 设置缓存时间
    _Refresh = datetime(now.year, now.month, now.day, 23, 55)        # 设置清除缓存时间
    
    while True:
        JHBuy2up, After_Cache_Dict = GetJHBuy2(_Cache, After_Cache_Dict)
        # 判断是否在交易时间
        if now > _start and now < _end:
            time.sleep(JH_Buy2_Interval)
        elif now > _Refresh:
            # 如果大于清除缓存时间,则清空dict
            After_Cache_Dict = {}
            time.sleep(NotTrade_Interval)
        else:
            time.sleep(NotTrade_Interval)

        now = datetime.now()


def update_rank():
    global UsrOrdList
    global Rank
    global UplimitSnapShot
    Rank       = []
    UsrOrdList = []
    while True:
        # 更新2期用户报单
        UsrOrdList_2 = GetUsrSendOrd()
        # 更新排名函数
        Rank = GetRank(UsrOrdList_2)
        # 更新3期用户报单

        # 更新涨停股票切片
        UplimitSnapShot = GetSnapShot(UsrOrdList_2)

        time.sleep(NotTrade_Interval)



'''
    启动更新数据的线程
    页面上需要更新的数据,分多个线程进行更新
'''
threads = [
    # 线程1  昨持仓线程
    threading.Thread(target=update_past_hold),
    # 线程2 今持仓线程
    threading.Thread(target=update_hold),
    # 线程3 统计用户启动策略线程
    threading.Thread(target=update_UsrOrd),
    # 线程4 统计主要信息线程(可撤订单列表\全息\50档)
    threading.Thread(target=Update_MainMsg),
    # 线程5 更新高于20日收
    threading.Thread(target=update_upper20close),
    # 线程6 更新集合买二量
    threading.Thread(target=update_jhbuy2),
    # 线程7 更新二期用户报单&排名线程/更新涨停队列线程
    threading.Thread(target=update_rank),
]


# 启动各个线程
for thread in threads:
    thread.daemon = True
    thread.start()


# 定义主页路由，渲染HTML模板
@app.route('/')
def index():
    return render_template('index_beta.html', 
                           code_set     = CodeSet,
                           data         = MainMsg,
                           past_hold    = Past_Hold,
                           hold         = Current_Hold,
                           userord      = User_StrOrd,
                           byd20close   = Upper20Close,
                           jhup         = JHBuy2up,
                           rank         = Rank,
                           snap_dict    = UplimitSnapShot
                        )

'''
    定义各个线程的路由
    用于分别加载各个进程的数据
'''
# 路由1  昨持仓线程
@app.route('/get_past_hold')
def get_past_hold():
    return jsonify(Past_Hold)

# 路由2 今持仓线程
@app.route('/get_current_hold')
def get_current_hold():
    return jsonify(Current_Hold)

# 路由3 统计用户启动策略线程
@app.route('/get_usr_str_ord')
def get_usr_str_ord():
    return jsonify(User_StrOrd)

# 路由4 统计主要信息线程(可撤订单列表\全息\50档)
@app.route('/get_main_msg')
def get_main_msg():
    print("路由返回数据 mainmsg={}".format(len(MainMsg)))
    return jsonify(MainMsg)

# 路由5 统计当前价格高于20日收
@app.route('/get_last_20_high')
def get_last_20_high():
    return jsonify(Upper20Close)

# 路由6 集合买二量递增
@app.route('/get_jhbuy2_up')
def get_jhbuy2_up():
    return jsonify(JHBuy2up)

# 路由7 更新涨停瞬间数据
@app.route('/get_uplimit_snapshot')
def get_uplimit_snapshot():
    return jsonify(UplimitSnapShot)

# 路由8 更新排名数据
@app.route('/get_rank')
def get_rank():
    return jsonify(Rank)


if __name__ == '__main__':
    app.run(debug=True)