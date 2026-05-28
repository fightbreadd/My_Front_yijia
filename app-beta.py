from flask import Flask, render_template, jsonify, redirect, url_for, session, request
from functools import wraps
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from datetime import datetime, timedelta
from enum import IntEnum
from io import BytesIO
from parse_stg_log import parseUserMsg, parseMpInstStream
import bcrypt
import os
import threading
import configparser
import redis
import time
import json
import pandas as pd
import numpy as np
import uuid
import random
import json


'''
    定义全局变量
'''
IsTest                    = False                                 # 记录是否测试版
Hold_Interval             = 20                                    # 盘中今仓的更新间隔
UsrOrd_Interval           = 3                                     # 盘中用户策略启动/用户报撤单查询间隔
Ord_Interval_Ahead        = 5                                     # 盘前获取用户可撤单的间隔
Ord_Interval_Ing          = 1.5                                   # 盘中获取用户可撤单的间隔
JH_Buy2_Interval          = 3                                     # 集合买二量期间更新频率
LastPr_Interval           = 5                                     # 查询当前价格的间隔
MonitorCode_Interval      = 10                                    # 查询策略股票间隔
Rank_Inerval              = 30                                    # 更新各系统报单排名数据
NotTrade_Interval         = 60                                    # 不在交易时间的更新间隔(单位s)
StockList_Interval        = 1.5                                   # 校验代码表是否上传至mongodb间隔


# 订单状态字典
STATE_DICT = {
    0:  "未知",
    1:  "已报",
    2:  "部分成交",
    3:  "全部成交",
    4:  "部成部撤",
    5:  "已撤",
    6:  "拒绝",
}


# 新中台订单状态字典
NEW_STATE_DICT = {
    0:  "未知",
    1:  "已报",
    2:  "已确认",
    3:  "部分成交",
    4:  "全部成交",
    5:  "部成部撤",
    6:  "已撤",
    7:  "待撤", 
    8:  "拒绝",
    9:  "预报单待执行",
    10: "预报单撤单",
    11: "预报单已执行", 
    12: "订单收盘退出",
}


# 策略信号字典
STRATEGY_DICT = {
    'BreakUpHigh1': "前一日烂板新高",
    'BreakUpHigh2': "前两日烂板新高",
    'BreakUpHigh3': "前三日烂板新高",
    'RGR1'        : "两阳夹一阴",
    'RGR2'        : "两阳夹两阴",
}


# 用户策略Acc
USRSTR_ACC = [3, 14, 15, 17, 7, 19, 10, 20, 21, 22, 23, 24, 27, 28, 30]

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


class QuoteTypes(IntEnum):
    UplimitInfo = 1,
    Tree = 2,
    Snap = 3,
    BigOrder = 4,
    FrontVol = 5,
    TradeReport = 6,


# python枚举类型 
class StrayegyCategories(IntEnum):
    Buy = 1
    Sell = 2
    Cancel = 3


class BuyStrategyTypes(IntEnum):
    CallauctionB2vol = 1,                                       # 集合竞价买二量
    ReUplimit = 2,                                              # 买一量涨停回封
    MinTotalAskVol = 3,                                         # 低总卖量买入
    B1vol = 4,                                                  # 买一量发单策略
    Manual = 5,                                                 # 手动买入
    Clocking = 6,                                               # 定时定量买入
    ClockingProportion = 7,                                     # 定时定比例买入

class SellStrategyTypes(IntEnum):
    Clocking = 1,                                               # 定时定量卖出
    ClockingProportion = 2,                                     # 定时定比例卖出
    Quick = 3,                                                  # 极速卖出（暂不实现）
    B1vol = 4,                                                  # 低买一量
    FollowBigOrder = 5,                                         # 委卖跟单
    B1volReduce = 6,                                            # 封单下降比例
    Manual = 7,                                                 # 手动卖出

class CancelStrategyTypes(IntEnum):
    B1vol = 1,                                                  # 低买一量
    BigOrder = 2,                                               # 委卖撤单
    AntiHeadshot = 3,                                           # 防爆头
    Clocking = 4,                                               # 自定义下降比例
    Reduce = 5,                                                 # 下降比例
    FallBack = 6,                                               # 极值回落
    Callauction = 7,                                            # 集合竞价撤单
    ManualSingle = 8,                                           # 手动撤单 指定一个订单
    ManualSell = 9,                                             # 手动全撤(卖出)
    ManualBuy = 10,                                             # 手动撤单已买清单界面


STRATEGY_MAP = {
    StrayegyCategories.Buy.value:{
        BuyStrategyTypes.CallauctionB2vol.value: "集合买二量买入",
        BuyStrategyTypes.ReUplimit.value: "破板回封买入", 
        BuyStrategyTypes.MinTotalAskVol.value: "压单扫板买入", 
        BuyStrategyTypes.B1vol.value: "买一量买入", 
        BuyStrategyTypes.Manual.value: "手动买入", 
        BuyStrategyTypes.Clocking.value: "定时定量买入", 
        BuyStrategyTypes.ClockingProportion.value: "定时定比例买入"
    },
    StrayegyCategories.Sell.value:{
        SellStrategyTypes.Clocking.value: "定时定量卖出",
        SellStrategyTypes.ClockingProportion.value: "定时定比例卖出",
        SellStrategyTypes.B1vol.value: "低卖一量卖出",
        SellStrategyTypes.FollowBigOrder.value: "委卖跟单卖出",
        SellStrategyTypes.B1volReduce.value: "封单下降比例卖出",
        SellStrategyTypes.Manual.value: "手动卖出"
    },
    StrayegyCategories.Cancel.value:{
        CancelStrategyTypes.B1vol.value: "封单量撤单",
        CancelStrategyTypes.BigOrder.value: "现卖委托撤单",
        CancelStrategyTypes.AntiHeadshot.value: "防爆头撤单",
        CancelStrategyTypes.Clocking.value: "自定义下降比例撤单",
        CancelStrategyTypes.Reduce.value: "下降比例撤单",
        CancelStrategyTypes.FallBack.value: "极值回落撤单",
        CancelStrategyTypes.Callauction.value: "集合竞价撤单",
        CancelStrategyTypes.ManualSingle.value: "手动撤单",
        CancelStrategyTypes.ManualSell.value: "手动撤单",
        CancelStrategyTypes.ManualBuy.value: "手动撤单"
    }
}


def GetWay(way:int):
    way_map = {
        QuoteTypes.UplimitInfo.value:"逐笔",
        QuoteTypes.Tree:"建树",
        QuoteTypes.Snap:"快照",
        QuoteTypes.BigOrder:"大单",
        QuoteTypes.FrontVol:"订单前买一量",
        QuoteTypes.TradeReport:"成交",
        7: "HAND",
    }
    if way not in way_map.keys():
        return way
    return way_map[way]


def GetStrategyName(stg_cate: int, stg_type:str):
    if stg_cate not in STRATEGY_MAP.keys() or stg_type not in STRATEGY_MAP[stg_cate].keys():
        print("error strategy cate:{} type:{}".format(stg_cate, stg_type))
    return STRATEGY_MAP[stg_cate][stg_type]


# 时间转换
def format_nanoseconds(nanoseconds):
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    ns = nanoseconds % 1000000000
    formatted_time = dt.strftime('%H:%M:%S')
    _time = formatted_time + '.' + str(ns).zfill(9)
    return _time


def Get_Nano(nanoseconds):
    ns = nanoseconds % 1000000000
    return ns


def NanoToHHMMSS(nanoseconds):
    s = nanoseconds // 1_000_000_000
    h, r = divmod(s, 3600)
    h = h % 24 + 8
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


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


def time_to_int(time_str):
    # 将字符串时间转换为datetime对象
    time_obj = datetime.strptime(time_str, "%H:%M:%S")
    # 转换为整数格式
    time_int = time_obj.hour * 10000 + time_obj.minute * 100 + time_obj.second
    return time_int


def MongoLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)

    # 登录行情数据库
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    user = conf.get(sec, "user")
    pwd = conf.get(sec, "pwd")
    uri = 'mongodb://{}:{}@{}:{}'.format(user, pwd, server, port)
    client  = MongoClient(uri)

    return client


# 登录redis
def RedisLogin(config: str, sec: str):
    """
    修复后的 Redis 连接函数：支持 SSL+密码组合，并增加了连接超时设置
    """
    import configparser
    import redis
    import os

    conf = configparser.ConfigParser()
    conf.read(config)
    
    # 1. 获取基础信息
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    db = conf.get(sec, "db_num")
    
    # 2. 获取密码 (如果存在)
    pwd = None
    if conf.has_option(sec, "pwd"):
        pwd = conf.get(sec, "pwd")

    # 3. 获取 SSL 配置 (默认为 0/False)
    use_ssl = 0
    if conf.has_option(sec, "use_ssl"):
        use_ssl = conf.getint(sec, "use_ssl")

    # 4. 建立连接
    try:
        if not use_ssl:
            # === 普通 TCP 连接 ===
            client = redis.Redis(
                host=server, 
                port=port, 
                db=db, 
                password=pwd,
                socket_connect_timeout=10, # 10秒超时，防止卡死
                socket_keepalive=True
            )
            print(f"Connecting to {server}:{port} db={db} pwd={'***' if pwd else 'None'} (Mode: Plain TCP)")
        else:
            # === SSL 加密连接 ===
            # 读取证书路径（如果有配置的话）
            ca_file = conf.get(sec, "cert_auth") if conf.has_option(sec, "cert_auth") else None
            cert_file = conf.get(sec, "cert") if conf.has_option(sec, "cert") else None
            key_file = conf.get(sec, "key") if conf.has_option(sec, "key") else None
            
            # 如果没有证书文件但开启了 use_ssl，通常意味着不需要客户端证书，只需由 ssl=True 触发
            ssl_reqs = 'required' if ca_file else 'none'

            client = redis.Redis(
                host=server, 
                port=port, 
                db=db, 
                password=pwd,
                ssl=True, 
                ssl_cert_reqs=ssl_reqs,
                ssl_ca_certs=ca_file, 
                ssl_certfile=cert_file, 
                ssl_keyfile=key_file,
                socket_connect_timeout=10
            )
            print(f"Connecting to {server}:{port} db={db} pwd={'***' if pwd else 'None'} (Mode: SSL/TLS)")
            
        return client

    except Exception as e:
        print(f"Error initializing Redis connection for [{sec}]: {e}")
        raise e

def GetUsrInfo(Table):
    UsrInfo = {}
    for data in Table.find():
        UsrInfo[data['usr']] = {"passwd"  : data["passwd"], 
                                "userid"  : data["userid"],
                                "permlev" : data["permlev"],
                                "syslist" : data["syslist"],
                            }
    return UsrInfo


def GetSymbolDict(Table):
    SymbolDict = {}
    for data in Table.find():
        SymbolDict[data['symbol']] = {'name': data['name'], 
                                      'close_20': data['max_close_20'] }

    return SymbolDict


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


def GetBoardStreamData(client, StreamKey: str, stream_id: int, BoardDict: dict):
    '''
        增量查询Stream数据
    '''
    cur_stream_id = stream_id
    list_data  = []
    read_data  = client.xread({StreamKey: stream_id})
    TestSymbol = ["000001", "600000"]
    # 是否读取完毕
    if len(read_data) < 1 or len(read_data[0]) <= 1:
        time.sleep(0.5)
        return cur_stream_id, list_data
    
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
                TradeVol = InitVol - int(Value["sellable_vol"]) - int(Value["frozen_vol"])                          # 剩余昨仓
                CurVol   = int(Value["cur_vol"]) - int(Value["sellable_vol"]) - int(Value["frozen_vol"])            # 今仓值
                CodeName = SymbolDict[Code]["name"] if Code in SymbolDict.keys() else Code
                    
                # 构造昨仓
                if InitVol > 0:
                    if HoldKey not in BoardDict[msg_key]['PastHold'].keys():        
                        BoardDict[msg_key]['PastHold'][HoldKey] = {"user": UsrName, "code": Code, "codename": CodeName, "vol": InitVol, 
                                                               "StartTime": 0, "EndTime": 0, "TradeVol": 0}
                    else:
                        BoardDict[msg_key]['PastHold'][HoldKey]["TradeVol"] = TradeVol
                # 构造今仓
                if CurVol > 0:
                    BoardDict[msg_key]['Hold'][HoldKey] = {"user": UsrName, "code": Code, "codename": CodeName, "vol": CurVol}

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
                if AccID not in USRSTR_ACC:
                    continue
                if Value["strategy"] in USRSTR_DICT.keys() and Value["strategy_params"]["open"] == 1:
                    Time     = NanoWithoutNs_to_HHMMSS(Value["time"])
                    UsrName  = AccNameDict[AccID] if AccID in AccNameDict.keys() else AccID
                    Code     = Value["strategy_params"]["code"]
                    CodeName = SymbolDict[Code]["name"] if Code in SymbolDict.keys() else Code
                    ConfKey  = str(AccID) + "_" + Time + "_" + Code
                    StgID    = Value['stg_id']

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
                    BoardDict[msg_key][ConfKey] = {"user": UsrName, "time": Time, "symbol": Code, "codename": CodeName, "msg": Msg}
            # 用户报单明细
            elif msg_key == b'log':
                # if 'stg_cat' in Value.keys() and Value['stg_cat'] == 1:
                #     print(Value)
                pass
            # 解析用户消息
            elif msg_key == b'user_log':
                pass
            elif msg_key in BoardDict.keys():
                # print(msg_id, json.loads(msg_data[msg_key].decode('utf-8')))
                BoardDict[msg_key].append(Value)
            else:
                continue
        except UnicodeDecodeError as err:
            print("UnicodeDecodeError:{}".format(err))
            continue
        except json.JSONDecodeError as errjson:
            print("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue

    return stream_id, BoardDict


# 获取rem昨仓(120-PastHold)
def QueryPastHold(Table, SymbolDict: dict):
    HoldDict = {}
    for data in Table.find():
        for Code, Vol in data['HoldDict'].items():
            Key = str(data['acc_id']) + "_" + Code        
            CodeName = SymbolDict[Code]['name'] if Code in SymbolDict.keys() else Code
            
            HoldDict[Key] = {'user': data['Name'], 'code':Code, 'codename': CodeName, 'vol': Vol}

    return HoldDict


# 获取今仓
def GetHold_Today(Table, HoldDict: dict):
    # 设置查询条件,cur_vol大于frozen + sellable为今仓
    query = {
        "$expr": {
            "$gt": [
                "$cur_vol", 
                {'$add': ["$frozen_vol", "$sellable_vol"]}
            ]
        }
    }

    for data in Table.find(query):
        AccNo = data['account_no'][:-2] if len(data['account_no']) >= 14 else data['account_no']
        if AccNo in NameDict.keys():
            AccID = NameDict[AccNo]['acc_id']
            Name  = NameDict[AccNo]['name']
        else:
            AccID = AccNo
            Name  = AccNo
        # 匹配代码名称
        CodeName = SymbolDict[data['code']]['name'] if data['code'] in SymbolDict.keys() else data['code']
        
        # 计算今仓数量
        Vol = data['cur_vol'] - data['sellable_vol']
        Key = str(AccID) + "_" + data['code']
        HoldDict[Key] = {"user": Name, "code": data["code"], "codename": CodeName, 'vol': Vol}

    return HoldDict


# 获取客户启动策略列表
def Get_UsrBuyStrCode(StrDict: dict, SymbolDict: dict):
    Table = client_47['Front_Info']["Usr_Str_Code"]

    for data in Table.find():
        if data['acc_id'] not in USRSTR_ACC:
            continue
        Usr    = data['name']
        Time   = data['time'].split(' ')[1]
        Symbol = data['code']
        StrKey = str(data['acc_id']) + "_" + Time + "_" + Symbol
        if Symbol in SymbolDict.keys():
            SymbolName = SymbolDict[Symbol]['name']
        else:
            SymbolName = Symbol
        if 'msg' in data.keys():
            Msg = data['msg']
        else:
            Msg = ""
        StrDict[StrKey] = {"user": Usr, "time": Time, "symbol": Symbol, "codename": SymbolName, "msg": Msg}

    StrList = list(StrDict.values())

    StrList = sorted(StrList, key=lambda x: x['time'])
    
    return StrList


# 更新成交量
def Get_SellTradeVol(client, HoldDict: dict):
    Table_Trade = client["Front_Info"]["totalposition"]

    for data in Table_Trade.find():
        if data["init_vol"] <= 0:
            continue
        Key = str(data["account_id"]) + "_" + data["code"]
        if Key not in HoldDict.keys():
            continue
        TradeVol = data["init_vol"] - data["sellable_vol"] - data["frozen_vol"]

        HoldDict[Key]["TradeVol"] = max(TradeVol, HoldDict[Key]["TradeVol"])

    return HoldDict


# 获取客户卖出单列表
def Get_UsrSellOrd(client, HoldDict: dict):
    Table_Sell = client["Front_Info"]["totalSellOrd"]

    for data in Table_Sell.find():
        # 剔除拒绝单
        if data['state'] == 6:
            continue
        acc_no = data['account_no'][:-2] if len(data['account_no']) >= 14 else data['account_no']
        acc_id = NameDict[acc_no]['acc_id'] if acc_no in NameDict.keys() else acc_no
        Key = str(acc_id) + '_' + data['code']
      
        if Key not in HoldDict.keys():
            continue
        # 没有卖出过
        if HoldDict[Key]["StartTime"] == 0:
            HoldDict[Key]["StartTime"] = data["order_time"]
        HoldDict[Key]["EndTime"] = data["order_time"]

    return list(HoldDict.values())


# 获取用户报单dict
def Get_UsrOrdMsg(client, basename: str, tablename: str, NameDict: dict, SymbolDict: dict):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    data_dict = {}
    test_list = ['000001', '600000']
    for data in table.find({"side": 1}):
        if data['code'] in test_list:
            continue
        key = str(data['account_id']) + '_' + str(data['order_id'])
        if len(data['account_no']) >= 14:
            acc_no = data['account_no'][:-2]
        else:
            acc_no = data['account_no']
        if acc_no in NameDict.keys():
            Usr = NameDict[acc_no]['name']
        else:
            Usr = acc_no
        if data['code'] in SymbolDict.keys():
            Name = SymbolDict[data['code']]['name']
        else:
            Name = data['code']
        data_dict[key] = {"code": data['code'], 'Name': Name, 'usr': Usr, 'local_id': data['order_id'], 'state': STATE_DICT[data['order_state']]}

    return data_dict


def GetUpRateRank(data_dict: dict, SymbolDict: dict):
    # 传入data_dict 结构为{code: [[time_list], [price_list]] }
    final_list = []
    for key, value in data_dict.items():
        # 计算1min/3min/5min内该股票涨幅
        uprate_1min = 0.0
        uprate_3min = 0.0
        uprate_5min = 0.0
        # print("key = ", key, "value = ", value)
        # 5min 涨幅(计算list最后一个值)
        if len(value[0]) > 1 and value[0][-1] - value[0][0] > timedelta(minutes=4, seconds=45): 
            uprate_5min = (value[1][-1] - value[1][0]) / value[1][0]

        # 1min/3min 涨幅 倒序减
        for _index, _value in enumerate(reversed(value[0])):
            # 若最近一次更新时间比_value时间超过1min,且1min涨幅未赋值(第一次),记录_index
            if value[0][-1] - _value > timedelta(minutes=1) and uprate_1min == 0:
                # 找到正序索引
                index = len(value[0]) - _index - 1
                # 最新值last_pr=value[1][-1] 对比1min前的值value[1][_index]
                uprate_1min = (value[1][-1] - value[1][index]) / value[1][index]
            if value[0][-1] - _value > timedelta(minutes=3) and uprate_3min == 0:
                # 找到正序索引
                index = len(value[0]) - _index - 1
                # 如果存在3min涨幅,则退出循环
                uprate_3min = (value[1][-1] - value[1][index]) / value[1][index]
                break

        final_list.append({"code": key, "uprate_1min": uprate_1min, "uprate_3min": uprate_3min, "uprate_5min": uprate_5min})
    
    # 找出前十
    MinLen = min(len(final_list), 10)
    final_list.sort(key=lambda x: x['uprate_1min'], reverse=True)
    final_list = final_list[:MinLen]

    for index, item in enumerate(final_list):
        if item['code'] in SymbolDict.keys():
            Name = SymbolDict[item['code']]['name']
        else:
            Name = item['code']
        item['rank']         = index + 1
        item['codename']     = Name
        item['uprate_1min']  = str(round(item['uprate_1min'] * 100, 2)) + "%"
        item['uprate_3min']  = str(round(item['uprate_3min'] * 100, 2)) + "%"
        item['uprate_5min']  = str(round(item['uprate_5min'] * 100, 2)) + "%"

    return final_list 
    
    
def Get_PriceDict(data: dict, PriceDict: dict):
    # 保留最少5min的数据,3s一次共100次
    Max_Price_Len = 100
    uptime = data['datatime']
    if data['code'] not in PriceDict.keys():
        # 如果code不在PriceDict的键值中,新增键值对
        PriceDict[data['code']] = [[uptime], [data['last_pr']]]
    else:
        # 如果code已在键值对中
        if uptime == PriceDict[data['code']][0][-1]:
            # 如果更新时间不变
            PriceDict[data['code']][1][-1] = data['last_pr']
        else:
            # 如果时间发生更新
            if len(PriceDict[data['code']][0]) < Max_Price_Len:
                # 如果不足最少5min的数据
                PriceDict[data['code']][0].append(uptime)
                PriceDict[data['code']][1].append(data['last_pr'])
            else:
                # 如果长度足够,删除最早的元素,再新增
                PriceDict[data['code']][0].pop(0)
                PriceDict[data['code']][1].pop(0)

                PriceDict[data['code']][0].append(uptime)
                PriceDict[data['code']][1].append(data['last_pr'])

    return PriceDict


def Get_TickLevel(Table, SymbolDict: dict, cyb_PrDict: dict, kcb_PrDict: dict, UpTimeDict: dict):
    # 高于20日收list
    close20_list = []
    MIN_Price = 0.00005

    for data in Table.find():
        try:
            Code = data['code']
            UpdateTime = int(data['datatime'].strftime("%H%M%S"))
            Name = Code if Code not in SymbolDict.keys() else SymbolDict[Code]['name']

            # 判断刷新时间(剔除停牌股票)
            if UpdateTime < 93000:
                continue
            # 剔除格式不正确股票
            if len(Code) < 6:
                continue
            # 剔除ST股票
            if "ST" in Name:
                continue

            # 构建 超过20日收高list
            if Code in SymbolDict.keys() and data['last_pr'] > SymbolDict[Code]['close_20'] - MIN_Price and SymbolDict[Code]['close_20'] > 0:
                Close20 = SymbolDict[Code]['close_20']
                close20_list.append({"code": Code, "codename": Name, "close20": Close20, "Lastpr": data['last_pr']})

            # 构建涨停次数dict
            if Code in UpTimeDict.keys():
                # 非首次涨停,更新时间/成交价/涨停次数
                if UpdateTime != UpTimeDict[Code]['time']:
                    UpTimeDict[Code]['time'] = UpdateTime
                    # 如果当前是涨停价且上一次成交价低于涨停价
                    if UpTimeDict[Code]['last_pr'] < data['uplimit_pr'] - MIN_Price and data['last_pr'] > data['uplimit_pr'] - MIN_Price:
                        UpTimeDict[Code]['uptimes'] += 1
                    UpTimeDict[Code]['last_pr'] = data['last_pr']
            elif data['last_pr'] > data['uplimit_pr'] - MIN_Price:
                # 首次涨停
                UpTimeDict[Code] = {'code': Code, 'codename': Name, 'time': UpdateTime, 'last_pr': data['last_pr'], 'uptimes': 1}

            # 构建 价格变动list
            if Code[0] == '3':
                # 获取创业板各股价格list
                cyb_PrDict = Get_PriceDict(data, cyb_PrDict)

            if Code[0] == '6' and Code[1] == '8':
                kcb_PrDict = Get_PriceDict(data, kcb_PrDict)

        except Exception as err:
            continue

    return close20_list, cyb_PrDict, kcb_PrDict, UpTimeDict


def is_decrease(lst: list):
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
            Name   = SymbolDict[data['code']]['name'] if data['code'] in SymbolDict.keys() else data['code']
            Market = 1 if data['code'][0] == '6' else 2
            Id = int(str(Market) + data['code'])
            value = {'_id': Id, 'code': data['code'], 'codename': Name, 'time': int(data['data_time'].strftime("%H%M%S")),
                     'buy2vol': data['b1vol_arr'][-10:], 'buy2amt': round(data['b1amt'] / 10000, 4), 'Is_Rise': True}
            # 当更新时间超过_Cache时间(9:16:30),则将满足条件的数据存入缓存
            if data['data_time'] >= _Cache:
                Cache_Dict[data['code']] = value

            data_list.append(value)
        else: 
            # 当不满足递增条件时,将上升标志取消,并添加进输出list
            if data['code'] in Cache_Dict.keys():
                Cache_Dict[data['code']]['Is_Rise'] = False
                data_list.append(Cache_Dict[data['code']])
            
    return data_list, Cache_Dict


def GetMonitorList(Table, SymbolDict: dict):
    data_list = []
    for data in Table.find():
        Code = data['code']
        if Code in SymbolDict.keys():
            CodeName = SymbolDict[Code]['name']
        else:
            CodeName = Code
        OccurTime = data['Time'].strftime("%H:%M:%S")
        Type = STRATEGY_DICT[data["type"]]
        data_list.append({"code": Code, "codename": CodeName, "time": OccurTime, "type": Type})

    data_list = sorted(data_list, key=lambda x: x['time'], reverse=False)

    return data_list


def GetUsrOrdDict(ord_list: list, NameDict: dict):
    OrdDict = {}
    Test_CodeList = ["000001", "600000"]
    for item in ord_list:
        if len(item["account_no"]) == 0:
            continue
        if item["code"] in Test_CodeList:
            continue
        if item["account_no"] in NameDict.keys():
            Name = NameDict[item["account_no"]]['name']
        else:
            Name = item["account_no"]
        key = item["code"]
        # key = item['code'] + '-' + item['order_time'].strftime("%H%M%S")
        if key not in OrdDict.keys():
            # 如果当前code不在字典中(新增股票)
            OrdDict[key] = {Name: [item["vol"]]}
        else:
            # 如果当前code在字典中,校验当前用户是否在二级字典中
            if Name not in OrdDict[key].keys():
                OrdDict[key][Name] = [item["vol"]]
            else:
                OrdDict[key][Name].append(item["vol"])
                
    # 去重
    for key, value in OrdDict.items():
        for _key, _value in value.items():
            _value = list(set(_value))
            OrdDict[key][_key] = _value

    return OrdDict


def GetOrdMsgDict(BaseDict: dict, OrdMsg_2: dict, OrdMsg_3: dict):
    NewOrdDict = {}

    for key, value in BaseDict.items():
        for _key, _value in value.items():
            if _value['_id'] in OrdMsg_2.keys():
                Session = OrdMsg_2[_value['_id']]['Session'] if 'Session' in OrdMsg_2[_value['_id']].keys() else 0
                _value['msg'] = OrdMsg_2[_value['_id']]['send_msg'] + ', ses:' + str(Session)
            elif _value['_id'] in OrdMsg_3.keys():
                Session = OrdMsg_3[_value['_id']]['Session'] if 'Session' in OrdMsg_3[_value['_id']].keys() else 0
                _value['msg'] = OrdMsg_3[_value['_id']]['send_msg'] + ', ses:' + str(Session)

            if key not in NewOrdDict.keys():
                NewOrdDict[key] = {_key: [{'msg': _value['msg']}, _value['VolList']]}
            else:
                NewOrdDict[key][_key] = [{'msg': _value['msg']}, _value['VolList']]
                    
    return NewOrdDict
    

def FindLastUplimit(DataList: list, OrdTime: int):
    # 对列表降序排序
    SortDataList = sorted(DataList, reverse=True)
    MatchTime = SortDataList[-1]
    for item in SortDataList:
        if item <= OrdTime:
            MatchTime = item
            break
    
    return MatchTime


'''
    OrdDict:  记录所有报单的dict
'''
def GetUplimitSnapShot(client, OrdDict: dict):
    CodeTimeDict = {}
    SnapshotDict = {}
    Table = client['UST_Cloud']['uplimit_snapshot']
    for data in Table.find():
        key = data['code'] + '-' + str(data['uplimit_time']).zfill(6)
        SnapshotDict[key] = data['vol_list']
        if data['code'] in CodeTimeDict.keys():
            CodeTimeDict[data['code']].append(data['uplimit_time'])
        else:
            CodeTimeDict[data['code']] = [data['uplimit_time']]

    FinalDict = {}
    # 添加一个dict,当客户在涨停之后报单时,写入同一个dict
    for key, value in OrdDict.items():
        if key in FinalDict.keys():
            FinalDict[key] = value
            FinalDict[key]['VolList'] = SnapshotDict[key]
        else:
            code = key.split('-')[0]
            # 找到不大于当前时间的最近一次涨停切片
            if code not in CodeTimeDict.keys():
                continue
            MatchTime = FindLastUplimit(CodeTimeDict[code], int(key.split('-')[1]))
            MatchKey = code + '-' + str(MatchTime).zfill(6)
            if MatchKey in FinalDict.keys():
                for _key, _value in value.items():
                    FinalDict[MatchKey][_key] = _value
            else:
                FinalDict[MatchKey] = value
                FinalDict[MatchKey]['VolList'] = SnapshotDict[MatchKey]

    return FinalDict


def GetUsrSendOrdList(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    data_list = []
    for data in table.find({"side": 1}):
        data_list.append(data)

    return data_list


def GetAllSendOrdDict(client, OrdDict: dict, NameDict: dict, SymbolDict: dict):
    # 该表已筛选出买入订单,并剔除测试单
    Table =  client['Front_Info']['totalSendOrd']

    ord_dict_2  = {}
    ord_dict_3  = {}
    data_dict   = {}
    for data in Table.find():
        # 剔除acc_no不正确订单
        if len(data['account_no']) <= 0: 
            continue
        # 剔除拒绝单
        if data['state'] == 6:
            continue
        # 获取acc_no
        acc_no = data['account_no'][:-2] if len(data['account_no']) >= 14 else data['account_no']

        # 获取用户名称+acc_id
        if acc_no in NameDict.keys():
            Usr = NameDict[acc_no]['name']
            acc_id = NameDict[acc_no]['acc_id']
        else:
            Usr = acc_no
            acc_id = 0
        # 获取股票名称
        CodeName = SymbolDict[data['code']]['name'] if data['code'] in SymbolDict.keys() else data['code']
        
        # 获取对应市场
        if data['code'][0] == '6':
            market = 1
        else:
            market = 2
        
        # 构造key值
        Key = str(acc_id) + '_' + str(market) + '_' + str(data['local_id'])
        # 区分2/3期订单
        if data['exec_id'] == -1:
            # 构造2期订单mongo信息字典(用于展示订单数据)
            IdentId = str(acc_id) + '_' + str(market) + '_' + str(data['exec_id'])
            ClxId   = 'NULL'
            ord_dict_2[Key] = {'code': data['code'], 'CodeName': CodeName, 'usr': Usr, 'local_id': data['local_id'], 'vol': data['vol'],
                               'clx_ident': ClxId, 'Ident_id': IdentId, 'state': STATE_DICT[data['state']],
                            }
        else:
            # 构造3期订单mongo信息字典(用于展示订单数据),IsMatch用于标记是否已匹配(避免多次重复匹配)
            IdentId = str(acc_id) + '_' + str(market) + '_' + str(data['exec_id'])
            ClxId   = str(acc_id) + '_' + str(market) + '_' + str(data['clx_exec_id'])
            ord_dict_3[Key] = {'code': data['code'], 'CodeName': CodeName, 'usr': Usr, 'local_id': data['local_id'], 'vol': data['vol'],
                               'clx_ident': ClxId, 'Ident_id': IdentId, 'state': STATE_DICT[data['state']],
                            }

        # 构造报单字典(用于展示全息图例)
        _Key = data['code'] + '-' + str(time_to_int(data['order_time'])).zfill(6)
        if _Key not in data_dict.keys():
            # vol 转换为手
            data_dict[_Key] = {Usr: [int(data['vol'] / 100)]}
        else:
            if Usr not in data_dict[_Key].keys():
                data_dict[_Key][Usr] = [int(data['vol'] / 100)]
            else:
                data_dict[_Key][Usr].append(int(data['vol'] / 100))

    for key, value in OrdDict.items():
        if key in data_dict.keys():
            for _key, _value in value.items():
                data_dict[key][_key] = _value
        else:
            data_dict[key] = value

    for key, value in data_dict.items():
        for _key, _value in value.items():
            _value = list(set(_value))
            data_dict[key][_key] = _value

    return ord_dict_2, ord_dict_3, data_dict


def SortByTime(item):
    key = list(item.keys())[0]
    return int(key.split('-')[1])


def GetRank(OrdList: list, UST_OrdDict: dict, SJ_OrdDict: dict, YF1_OrdDict: dict, HXF_OrdDict: dict):
    Rank_List = []

    UST_ACC    = '1600001039'
    SJ_ACC     = '02709900326501'
    YF1_ACC    = '02700000003101'
    HXF_ACC    = '02709900344201'
    test_symbol = ['000001', '600000']

    # 遍历用户已报单list
    for item in OrdList:
        # 没有acc_no\买入次数\当前报单位次\SeqNum
        if len(item['account_no']) <= 0 or 'buy_times' not in item.keys() or 'seq' not in item.keys() or 'Idx' not in item.keys():
            continue
        # 如果是测试股票/上海股票
        if item['code'] in test_symbol or item['code'][0] == '6':
            continue
        # 股票代码 + 报单轮次
        key = item['code'] + str(item['buy_times'])
        if item['account_no'] == UST_ACC and item['Idx'] == 0:
            if key not in UST_OrdDict.keys():
                # 新增
                UST_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            elif item['seq'] != 0:
                # 如果key已在缓存队列,但seq变为0,说明重启,不更新数据
                UST_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == SJ_ACC:
            if key not in SJ_OrdDict.keys():
                SJ_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < SJ_OrdDict[key][1] or SJ_OrdDict[key][1] == 0):
                SJ_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == YF1_ACC:
            if key not in YF1_OrdDict.keys():
                YF1_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < YF1_OrdDict[key][1] or YF1_OrdDict[key][1] == 0):
                YF1_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == HXF_ACC:
            if key not in HXF_OrdDict.keys():
                HXF_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < HXF_OrdDict[key][1] or HXF_OrdDict[key][1] == 0):
                HXF_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]

    _ust   = set(UST_OrdDict.keys())
    _sj    = set(SJ_OrdDict.keys())
    _yf1   = set(YF1_OrdDict.keys())
    _hxf   = set(HXF_OrdDict.keys())
    # 合并key
    all_keys = list(_ust | _sj | _yf1 | _hxf)

    # print(len(UST_OrdDict), len(SJ_OrdDict), len(YF1_OrdDict), len(HXF_OrdDict), len(all_keys))

    for item in all_keys:
        if item in UST_OrdDict.keys():
            _key = item[0:6] + '-' + UST_OrdDict[item][0]
            UST_Seq = UST_OrdDict[item][1]

            if item in SJ_OrdDict.keys():
                SJ_Seq = SJ_OrdDict[item][1]
            else:
                SJ_Seq = 0

            if item in YF1_OrdDict.keys():
                YF1_Seq = YF1_OrdDict[item][1]
            else:
                YF1_Seq = 0

            if item in HXF_OrdDict.keys():
                HXF_Seq = HXF_OrdDict[item][1]
            else:
                HXF_Seq = 0
        elif item in SJ_OrdDict.keys():
            _key = item[0:6] + '-' + SJ_OrdDict[item][0]
            UST_Seq = 0
            SJ_Seq = SJ_OrdDict[item][1]

            if item in YF1_OrdDict.keys():
                YF1_Seq = YF1_OrdDict[item][1]
            else:
                YF1_Seq = 0

            if item in HXF_OrdDict.keys():
                HXF_Seq = HXF_OrdDict[item][1]
            else:
                HXF_Seq = 0
        elif item in YF1_OrdDict.keys():
            _key = item[0:6] + '-' + YF1_OrdDict[item][0]
            UST_Seq = 0
            SJ_Seq  = 0
            YF1_Seq = YF1_OrdDict[item][1]

            if item in HXF_OrdDict.keys():
                HXF_Seq = HXF_OrdDict[item][1]
            else:
                HXF_Seq = 0
        else:
            UST_Seq = 0
            SJ_Seq  = 0
            YF1_Seq = 0
            HXF_Seq = 0

        # 如果仅一家报单
        count_zeros = (UST_Seq == 0) + (SJ_Seq == 0) + (YF1_Seq == 0) + (HXF_Seq == 0)
        if count_zeros >= 3:
            continue
        
        # 构造value
        _value = {'ust': UST_Seq, 'sj': SJ_Seq, "yf1": YF1_Seq, 'hxf': HXF_Seq}
        Rank_List.append({_key : _value})

    Rank_List.sort(key=SortByTime)

    # for item in Rank_List:
    #     print(item)
            
    return Rank_List, UST_OrdDict, SJ_OrdDict, YF1_OrdDict, HXF_OrdDict


# 获取ust可撤单数据-47
def GetSendOrdUst(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)
    
    namedict = {
        9: 'UST',
        7: 'SJ',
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
        if data['account_id'] not in namedict.keys():
            Name = data['account_id']
        else:
            Name = namedict[data['account_id']]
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
            Name = NameDict[acc_no]['name']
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


def validate_csv_columns(period, df):
    """验证CSV是否包含所需的列"""
    # 定义各周期所需的列
    if period == '2期':
        required_columns = ['symbol', 'type']
    elif period == '3期':
        required_columns = ['symbol']
    else:
        return pd.DataFrame(), False, "无效的按钮"
    
    # 检查所需列是否都在DataFrame中
    missing_columns = [col for col in required_columns if col not in df.columns]
    
    if missing_columns:
        return pd.DataFrame(), False, f"缺少必要的列：{', '.join(missing_columns)}"
    else:
        df = df[required_columns].copy()
        value_counts = df['symbol'].value_counts()

        # 将symbol列转换为字符串并左补齐0至6位
        df['symbol'] = df['symbol'].astype(str).str.zfill(6)
        
        # 验证重复项
        duplicates = value_counts[value_counts > 1].index.tolist()

        if len(duplicates) > 0:
            return pd.DataFrame(), False, f"以下代码存在重复项:{duplicates}"

        df['_id'] = df['symbol'].astype(int)

        return df, True, "验证通过"


def process_csv_file(period, df):
    """处理上传的CSV文件并存储到数据库"""
    # 确定要操作的集合
    collection_name = f'StockList_{period[0]}'  # 从"2期"或"3期"中提取数字
    collection = client_47['Stock_Info'][collection_name]

    df, Verfy, msg = validate_csv_columns(period, df)
    if not Verfy:
        return Verfy, msg
    
    collection.delete_many({})
    
    try:
        data = df.to_dict('records')
        
        # 批量插入数据
        if data:
            result = collection.insert_many(data)
            msg = f"成功插入 {len(result.inserted_ids)} 条数据到 {period} 数据库"
            return True, msg
        else:
            msg = f"{period} 代码表为空"
            return False, msg      
    except PyMongoError as e:
        error_msg = f"MongoDB操作失败 {str(e)}"
        return False, error_msg


# 获取3期新中台看板数据集合
def GetBoardData(stream_id: int, BoardDict: dict):
    StreamKey = "pp_data"

    stream_id, BoardDict = GetBoardStreamData(client_r_47, StreamKey, stream_id, BoardDict)

    # # 昨仓
    # for key, value in BoardDict[b'position']["PastHold"].items():
    #     print(key, value)

    # 今仓
    # for key, value in BoardDict[b'position']["Hold"].items():
    #     print(key, value)

    # 策略信息
    # for key, value  in BoardDict[b'config'].items():
    #     print(key, value)

    # 报单信息
    # for key, value in BoardDict[b'order'].items():
    #     print(key, value)

    return stream_id, BoardDict


# 获取昨仓
def GetPastHold(HoldDict: dict):
    PastHoldList = []
    
    # 获取用户昨持仓,并将acc_no和name记入内存
    PastHold = QueryPastHold(client_47["Front_Info"]["PastHold"], SymbolDict)

    # 加入原3期持仓+2期持仓
    for key, value in PastHold.items():
        if key not in HoldDict.keys():
            HoldDict[key] = value
            HoldDict[key]['StartTime'] = 0
            HoldDict[key]['EndTime']   = 0
            HoldDict[key]['TradeVol']  = 0
            HoldDict[key]['msg']       = {}

    # for key, value in HoldDict.items():
    #     print(key, value)

    # 更新成交量
    HoldDict = Get_SellTradeVol(client_47, HoldDict)
    # 更新成交时间
    PastHoldList = Get_UsrSellOrd(client_47, HoldDict)
    # 按用户排序
    PastHoldList = sorted(PastHoldList, key=lambda x: x['user'])

    return PastHoldList


def GetHold(HoldDict: dict):
    # 120 今持仓
    HoldDict = GetHold_Today(client_47["Front_Info"]["totalposition"], HoldDict)
    # 47  今持仓
    HoldDict = GetHold_Today(client_47["UST_Cloud"]["userposition"], HoldDict)
    # 用户今持仓
    Hold = list(HoldDict.values())
    # 排序
    Hold = sorted(Hold, key=lambda x: x['user'], reverse=True)

    return Hold


def GetUsrOrdMsg():
    # 获取用户报撤单数据
    basename  = "UST_Cloud"
    tablename = "userorder"
    OrdDict = Get_UsrOrdMsg(client_47, basename, tablename, NameDict, SymbolDict)

    return OrdDict


def Get_UpGrade_Msg_2(client, OrdMsg: dict, OrdDict: dict, Locat: int):
    # 获取2期订单报撤明细
    list_data = client.lrange('StgLog', 0, -1)
    parsed_data = []
    # 逐条解析JSON格式的数据，并添加异常处理
    for item in list_data:
        try:
            parsed_data.append(json.loads(item))
        except json.JSONDecodeError as e:
            continue
    # 输出解析后的数据查看结果
    for data in parsed_data:
        if data['code'][0] == '6':
            market = 1
        else:
            market = 2
        key = str(data['account_id']) + '_' + str(market) + '_' + str(data['exec_id'])
        # 策略大类-买入
        if data['stg_cat'] == 1:
            if key in OrdDict.keys():
                OrdMsg[key] = OrdDict[key]
                ApiNs = Get_Nano(data['msg']['atime']) if 'atime' in data['msg'].keys() else 0
                OrdMsg[key]['stg_name'] = data['stg_name']
                OrdMsg[key]['quote_ns'] = data['msg']['ltime']
                OrdMsg[key]['send_msg'] = "{},seq={},b1vol={}>{}".format(format_nanoseconds(data['msg']['ltime']), 
                                                                         data['msg']['seq'], data['msg']['b1vol'], data['msg']['min_vol'])
                OrdMsg[key]['ApiNs']    = ApiNs
                if 'session_id' in data['msg'].keys():
                    OrdMsg[key]['Session'] = data['msg']['session_id']
                else:
                    OrdMsg[key]['Session'] = 0 
                OrdMsg[key]['clx_stg']  = "NULL"
                OrdMsg[key]['msg']      = "NULL"
        # 策略大类-撤单(撤单msg晚于报单msg)
        elif data['stg_cat'] == 3:
            if key in OrdMsg.keys():
                OrdMsg[key]['clx_stg'] = data['stg_name']
                if   data['stg_name'] == 'DEAL':
                    OrdMsg[key]['clx_msg'] = "last {} seconds".format(data['msg']['last_sec'])
                elif data['stg_name'] == 'TICK':
                    OrdMsg[key]['clx_msg'] = "b1vol={} < max_vol={}*{}".format(data['msg']['now_b1vol'], data['msg']['min_vol'], data['msg']['decrease_r'])
                elif data['stg_name'] == 'R1R2':
                    OrdMsg[key]['clx_msg'] = "r1r2={}, myb1vol={} < {}".format(data['msg']['r1r2'], data['msg']['my_b1vol'], data['msg']['min_vol'])
                elif data['stg_name'] == 'SELL_CANCEL':
                    OrdMsg[key]['clx_msg'] = 'sellqty={}, myb1vol={} < {}'.format(data['msg']['sell_qty'], data['msg']['my_b1vol'], data['msg']['min_vol'])
                elif data['stg_name'] == 'TOTALAMT':
                    OrdMsg[key]['clx_msg'] = "Totalb1vol={} < {}".format(data['msg']['now_b1vol'], data['msg']['min_vol'])
                elif data['stg_name'] == 'B1TICK':
                    OrdMsg[key]['clx_msg'] = "myb1vol={} < pastb1vol={}*{}, b1volahead={}<{} at {} second".format(
                        data['msg']['now_b1vol'], data['msg']['past_b1vol'], data['msg']['decrease_r'], data['msg']['my_b1vol'], data['msg']['min_vol'], data['msg']['last_sec'] 
                    )
                elif data['stg_name'] == 'B1VOL':
                    OrdMsg[key]['clx_msg'] = "myb1vol={} < {} at {} second".format(data['msg']['my_b1vol'], data['msg']['min_vol'], data['msg']['last_sec'])
                elif data['stg_name'] == 'FIND_DELAY':
                    OrdMsg[key]['clx_msg'] = "NotFind in {} ms".format(data['msg']['last_sec'])
                else:
                    OrdMsg[key]['clx_msg'] = "NULL"

    # 更新本次读取到的位置
    Locat += len(list_data)

    # for key, value in OrdMsg.items():
    #     if key[0:2] == '3_' and value['code'] == '001287':
    #         print(key, value)

    return OrdMsg, Locat


# 校验订单OrdMsg-key值是否齐备
def CheckOrdMsgKey(DictValue: dict):
    KeyListStr = ['stg_name', 'send_msg', 'clx_stg', 'clx_msg']
    KeyListInt = ['quote_ns', 'ApiNs', 'Session']
    for item in KeyListStr:
        if item not in DictValue.keys():
            DictValue[item] = "NULL"
    for item in KeyListInt:
        if item not in DictValue.keys():
            DictValue[item] = 0
    

def GetTimeStr(timestamp:int):
    '''
    时间戳转字符串
    '''
    return datetime.fromtimestamp(timestamp).strftime('%H:%M:%S')


def Get_UpGrade_Msg_3(client, OrdMsg: list, OrdDict: dict, Locat: int):
    # 获取3期订单报撤明细
    list_data   = client.lrange('StgLog_3', 0, -1)
    parsed_data = []
    # 逐条解析JSON格式的数据，并添加异常处理
    for item in list_data:
        try:
            parsed_data.append(json.loads(item))
        except json.JSONDecodeError as e:
            continue
    # 获取报单信息msg
    RedisMsg_Dict = {}
    # 输出解析后的数据查看结果
    for data in parsed_data:
        # 记录当前doc是否需要校验
        IsCheckKeys = False
        market = 1 if data['code'][0] == '6' else 2
        key = str(data['account_id']) + '_' + str(market) + '_' + str(data['exec_id'])

        # 手动报单(买/卖/撤)没有msg_type
        if 'msg_type' not in data.keys():
            ApiNs = Get_Nano(data['msg']['atime']) if 'atime' in data['msg'].keys() else 0
            Time = NanoWithoutNs_to_HHMMSS(data['time']) if 'time' in data.keys() else '00:00:00'
            # 区分买入/撤单
            if data['stg_cat'] == StrayegyCategories.Buy:
                stg_name = GetStrategyName(data['stg_cat'], data['stg_type'])
                VolStr = str(data['msg']['vol'][0]) + '...' if len(data['msg']['vol']) > 1 else str(data['msg']['vol'][0]) 
                PriceStr = str(data['msg']['price'])
                send_msg = "{} Vol={}, Price={}".format(Time, VolStr, PriceStr)
                if key in RedisMsg_Dict.keys():
                    RedisMsg_Dict[key]['stg_name'] = stg_name
                    RedisMsg_Dict[key]['send_msg'] = send_msg
                    RedisMsg_Dict[key]['ApiNs']    = ApiNs
                else:
                    RedisMsg_Dict[key] = {'stg_name': stg_name, 'send_msg': send_msg, 'ApiNs': ApiNs}
                IsCheckKeys = True
            elif data['stg_cat'] == StrayegyCategories.Cancel:
                clx_stg = GetStrategyName(data['stg_cat'], data['stg_type'])
                clx_msg = '手动撤单'
                if key in RedisMsg_Dict.keys():
                    RedisMsg_Dict[key]['clx_stg'] = clx_stg
                    RedisMsg_Dict[key]['clx_msg'] = clx_msg
                    RedisMsg_Dict[key]['ApiNs']   = ApiNs
                else:
                    RedisMsg_Dict[key] = {'clx_stg': clx_stg, 'clx_msg': clx_msg, 'ApiNs': ApiNs}

                IsCheckKeys = True
            else:
                # 卖出不写入字典
                pass
        # 非手动报单的情况下存在msg_type
        else:  
            # 策略日志-1,用于写出报撤单策略和msg, stg_cat区分买卖撤
            if data['msg_type'] == 1 and data['stg_cat'] == StrayegyCategories.Buy:
                stg_name = GetStrategyName(data['stg_cat'], data['stg_type'])
                WayStr = GetWay(data["msg"]["way"])
                Seq = data["msg"]["seq"] if "seq" in data["msg"].keys() else 0
                CondVol = data["msg"]["cond_vol"] if "cond_vol" in data["msg"].keys() else 0
                QuoteNsStr = format_nanoseconds(data['msg']['ltime']) if 'ltime' in data["msg"].keys() else '0'
                QuoteNs = data['msg']['ltime'] if 'ltime' in data["msg"].keys() else 0
                # 构造msg
                if data["stg_type"] == BuyStrategyTypes.CallauctionB2vol.value:
                    b2vol = data["msg"]["b2vol"]
                    if QuoteNs > 0 and Seq > 0:
                        Msg = "{},seq={},B2vol:{b2vol} > {cond_vol} By {way}".format(QuoteNsStr,Seq,b2vol=b2vol, cond_vol=CondVol, way=WayStr)
                    else:
                        Msg = "B2vol:{b2vol} > {cond_vol} By {way}".format(b2vol=b2vol, cond_vol=CondVol, way=WayStr)
                elif data["stg_type"] == BuyStrategyTypes.B1vol or data["stg_type"] == BuyStrategyTypes.ReUplimit:
                    b1vol = data["msg"]["b1vol"]
                    if "totalaskvol" in data["msg"].keys():
                        b1vol -= data["msg"]["totalaskvol"]
                    Msg = "{},Seq={seq},b1vol={b1vol}>{cond_vol} By {way}".format(QuoteNsStr, seq=Seq, b1vol=b1vol, cond_vol=CondVol, way=WayStr)
                elif data["stg_type"] == BuyStrategyTypes.MinTotalAskVol.value:
                    b1vol = data["msg"]["b1vol"] if 'b1vol' in data['msg'].keys() else 0
                    totalaskvol = data["msg"]["totalaskvol"] if 'totalaskvol' in data['msg'].keys() else 0
                    Msg = "{},seq={seq},TotalAskVol={totalaskvol}<{cond_vol} By {way}".format(QuoteNsStr, seq=Seq,
                            totalaskvol=totalaskvol-b1vol, cond_vol=CondVol,  way=WayStr)
                elif data["stg_type"] == BuyStrategyTypes.Manual.value:
                    Time = NanoWithoutNs_to_HHMMSS(data['time']) if 'time' in data.keys() else '00:00:00'
                    VolStr = str(data['msg']['vol'][0]) + '...' if len(data['msg']['vol']) > 1 else str(data['msg']['vol'][0]) 
                    price = data["msg"]["price"]
                    Msg = "{} Vol={}, Price={}".format(Time, VolStr, price)
                elif data["stg_type"] == BuyStrategyTypes.Clocking.value or data["stg_type"] == BuyStrategyTypes.ClockingProportion.value:
                    key = "unknown"
                    price = 0.00
                    for k in data["msg"].keys():
                        if k.endswith("pr"):
                            key = k
                            price = data["msg"][k]
                            break
                    sended_vol = data["msg"]["sended_vol"]
                    target_vol = data["msg"]["target_vol"]
                    conf_price = data["msg"]["cond_price"]
                    vol = data["msg"]["send_vol"]
                    Time = data['msg']['qtime'] if 'qtime' in data['msg'].keys() else 0
                    Msg = "{},{key}:{price:.2f}<={cond_price:.2f} Vol={vol} {sended_vol}/{target_vol}".format(Time,
                        key=key, price=price, cond_price=conf_price, vol=vol, sended_vol=sended_vol, target_vol=target_vol)
                else:
                    Msg = "By Buy {}".format(Time, data["stg_type"])
                
                if key in RedisMsg_Dict.keys():
                    RedisMsg_Dict[key]['send_msg'] = Msg
                    RedisMsg_Dict[key]['stg_name'] = stg_name
                    RedisMsg_Dict[key]['quote_ns'] = QuoteNs
                else:
                    RedisMsg_Dict[key] = {'send_msg': Msg, 'stg_name': stg_name, 'quote_ns': QuoteNs}

                IsCheckKeys = True
            # 撤单策略信息
            elif data['msg_type'] == 1 and data['stg_cat'] == StrayegyCategories.Cancel:
                stg_name = GetStrategyName(data['stg_cat'], data['stg_type'])
                WayStr = GetWay(data["msg"]["way"])
                CondVol = data["msg"]["cond_vol"] if "cond_vol" in data["msg"].keys() else 0
                if data["stg_type"] == CancelStrategyTypes.B1vol.value:
                    b1vol = data["msg"]["b1vol"]
                    if "totalaskvol" in data["msg"].keys():
                        b1vol -= data["msg"]["totalaskvol"]
                    Msg = "b1vol:{b1vol} < {cond_vol} By {way}".format(b1vol=b1vol, cond_vol=CondVol, way=WayStr)
                elif data["stg_type"] == CancelStrategyTypes.BigOrder.value:
                    sell_vol = data["msg"]["sell_vol"]
                    Msg = "Sellvol:{sell_vol} > {cond_vol}".format(sell_vol=sell_vol, cond_vol=CondVol)
                elif data["stg_type"] == CancelStrategyTypes.AntiHeadshot.value:
                    if data["msg"]["way"] == QuoteTypes.FrontVol.value:
                        b1vol = data["msg"]["b1vol"]
                        front_vol = data["msg"]["front_vol"]
                        cond_vol = data["msg"]["cond_vol"]
                        if front_vol < cond_vol:
                            Msg = "Frontvol:{front_vol} < {cond_vol} By {way}".format(front_vol=front_vol, cond_vol=CondVol, way=WayStr)
                        else:
                            Msg = "b1vol:{b1vol} < 2 X {cond_vol} By {way}".format(b1vol=b1vol, cond_vol=CondVol, way=WayStr)
                    else:
                        trade_time = GetTimeStr(data["msg"]["trade_time"])
                        end_time = GetTimeStr(data["msg"]["end_time"])
                        Msg = "TradeTime:{trade_time} < {end_time} By {way}".format(trade_time=trade_time, end_time=end_time, way=WayStr)
                elif data["stg_type"] == CancelStrategyTypes.Clocking.value or data["stg_type"] == CancelStrategyTypes.Reduce.value:
                    b1vol = data["msg"]["b1vol"]
                    last_b1vol = data["msg"]["last_b1vol"]
                    ratio = data["msg"]["ratio"]
                    Msg = "b1vol{b1vol} < {last_b1vol} X {ratio}% By {way}".format(b1vol=b1vol, last_b1vol=last_b1vol, ratio=100-ratio, way=WayStr)
                elif data["stg_type"] == CancelStrategyTypes.FallBack.value:
                    b1vol = data["msg"]["b1vol"]
                    max_b1vol = data["msg"]["max_b1vol"]
                    ratio = data["msg"]["ratio"]
                    Msg = "b1vol{b1vol} < {max_b1vol} X {ratio}% By {way}".format(b1vol=b1vol, max_b1vol=max_b1vol, ratio=100-ratio, way=WayStr)
                elif data["stg_type"] == CancelStrategyTypes.Callauction.value:
                    cancel_vol = data["msg"]["cancel_vol"]
                    Msg = "Cancelvol:{cancel_vol} > {cond_vol} By {way}".format(cancel_vol=cancel_vol, cond_vol=CondVol, way=WayStr)
                elif data["stg_type"] == CancelStrategyTypes.ManualSingle.value or\
                    data["stg_type"] == CancelStrategyTypes.ManualSell.value or\
                    data["stg_type"] == CancelStrategyTypes.ManualBuy.value:
                    Msg = ''
                else:
                    Msg = "Cancel by {}".format(data["stg_type"])

                if key in RedisMsg_Dict.keys():
                    RedisMsg_Dict[key]['clx_msg'] = Msg
                    RedisMsg_Dict[key]['clx_stg'] = stg_name
                else:
                    RedisMsg_Dict[key] = {'clx_msg': Msg, 'clx_stg': stg_name}
                
                IsCheckKeys = True
            # 报单日志-2,用于获取session值
            elif data['msg_type'] == 2:
                ApiNs = Get_Nano(data['atime']) if 'atime' in data.keys() else 0
                Session = data['session_id']
                if key in RedisMsg_Dict.keys():
                    RedisMsg_Dict[key]['Session'] = Session
                    RedisMsg_Dict[key]['ApiNs']   = ApiNs
                else:
                    RedisMsg_Dict[key] = {'Session': Session, 'ApiNs': ApiNs}
                
                IsCheckKeys = True
            # 撤单-3
            elif data['msg_type'] == 3:
                pass
            # 定位-5
            elif data['msg_type'] == 5:
                pass
            # 其他msg_type类型或 策略-卖出类型
            else:
                pass
        
        # 如果构造了RedisMsg_Dict,则需要校验key值否齐备,不足补齐
        if IsCheckKeys:
            CheckOrdMsgKey(RedisMsg_Dict[key])

    # 根据redismsg构造msg_dict(1个key可能对应多个订单,匹配ident_id)
    for key, value in OrdDict.items():
        # 匹配报单
        if value['Ident_id'] in RedisMsg_Dict.keys():
            OrdMsg[key] = value
            OrdMsg[key]['stg_name'] = RedisMsg_Dict[value['Ident_id']]['stg_name']
            OrdMsg[key]['send_msg'] = RedisMsg_Dict[value['Ident_id']]['send_msg']
            OrdMsg[key]['quote_ns'] = RedisMsg_Dict[value['Ident_id']]['quote_ns']
            OrdMsg[key]['ApiNs']    = RedisMsg_Dict[value['Ident_id']]['ApiNs']
            OrdMsg[key]['clx_stg']  = RedisMsg_Dict[value['Ident_id']]['clx_stg']
            OrdMsg[key]['clx_msg']  = RedisMsg_Dict[value['Ident_id']]['clx_msg']
            OrdMsg[key]['Session']  = RedisMsg_Dict[value['Ident_id']]['Session']
        # 匹配撤单
        if value['clx_ident'] in RedisMsg_Dict.keys() and value['state'] == '已撤':
            # 如果没有匹配到报单策略
            if key not in OrdMsg.keys():
                OrdMsg[key] = value
                OrdMsg[key]['stg_name'] = 'HAND'
            # 已撤但无clx_ident->手动撤单
            if value['clx_ident'][-1] == '0':
                OrdMsg[key]['clx_stg'] = 'HAND'
                OrdMsg[key]['clx_msg'] = '手动撤单'
            else:
                # 如果该订单撤单,则重新赋值撤单策略
                OrdMsg[key]['clx_stg']  = RedisMsg_Dict[value['clx_ident']]['clx_stg']
                OrdMsg[key]['clx_msg']  = RedisMsg_Dict[value['clx_ident']]['clx_msg']

    # 更新本次读取到的位置
    Locat += len(list_data)

    return OrdMsg, Locat


def TransFormShowData(DataList: list):
    if len(DataList) == 0:
        return pd.DataFrame()
    df = pd.DataFrame(DataList)

    # 行情到柜台列
    df['行情到柜台'] = np.where(df['quotens'] != 0, df['recvns'] - df['quotens'], 0)
    # 策略机到柜台列
    df['策略机到柜台'] = np.where(df['apins'] != 0, df['recvns'] - df['apins'], 0) 
    # 穿柜台时间列
    df['穿柜台时间'] = df['sendns'] - df['recvns']
    # 回报时间列-转化为ms时间
    df['回报时间'] = ((df['acptns'] - df['sendns']) / 1000000).round(3)

    # 新增Time, QuoteNs, RecvNs, SendNs, AcptNs列
    df['QuoteNs'] = np.where(df['quotens'] == 0, 0, df['quotens'].apply(Get_Nano))
    df['Time'] = np.where(df['quotens'] == 0, df['recvns'].apply(NanoToHHMMSS), df['quotens'].apply(NanoToHHMMSS))
    df['RecvNs'] = df['recvns'].apply(Get_Nano)
    df['SendNs'] = df['sendns'].apply(Get_Nano)
    df['AcptNs'] = df['acptns'].apply(Get_Nano)

    df = df[['usr', 'code', 'CodeName', 'local_id', 'Vol', 'Time', 'QuoteNs', 'RecvNs', 'SendNs', 'AcptNs', '行情到柜台', '策略机到柜台', '穿柜台时间', '回报时间']]

    # file_out = './script/GT_Data/GTData.csv'
    # df.to_csv(file_out, encoding='gbk')

    # 按用户分组并统计每个指标（跳过值为0的数据点）
    result = pd.DataFrame()
    
    # 先统计每个用户的记录总数
    count_stats = df.groupby('usr').size().reset_index(name='记录总数')
    
    for col in ['行情到柜台', '穿柜台时间', '回报时间']:
        # 筛选当前指标非零的数据并按用户分组统计
        mask = df[col] != 0
        col_stats = df[mask].groupby('usr')[col].agg(['max', 'min', 'mean', 'median']).reset_index()
        
        # 重命名统计列以区分不同指标
        col_stats.columns = ['usr'] + [f'{col}_{stat}' for stat in ['max', 'min', 'mean', 'median']]
        
        # 合并统计结果
        if result.empty:
            result = col_stats
        else:
            result = pd.merge(result, col_stats, on='usr', how='outer')
    
    # 将记录总数合并到最终结果中
    result = pd.merge(result, count_stats, on='usr', how='left')
    
    return df
    

def GetEagData(Table, OrdMsg: dict, NameDict: dict, SymbolDict: dict):
    OrdList = []
    for data in Table.find():
        acc_no = data['acc_no'][:-2] if len(data['acc_no']) >= 14 else data['acc_no']
        if acc_no in NameDict.keys():
            AccId = NameDict[acc_no]['acc_id']
            Name  = NameDict[acc_no]['name']
        else:
            AccId = acc_no
            Name  = acc_no
        Market = '1' if data['code'][0] == '6' else '2'
        Key = str(AccId) + '_' + Market + '_' + data['local_id']
        CodeName = SymbolDict[data['code']]['name'] if data['code'] in SymbolDict.keys() else data['code']
        QuoteNs  = OrdMsg[Key]['quote_ns'] if Key in OrdMsg.keys() else 0
        if Key not in OrdMsg.keys() or OrdMsg[Key]['quote_ns'] == 0:
            ApiNs = 0
        else:
            ApiNs = int(OrdMsg[Key]['quote_ns'] / 1000000000) * 1000000000 + OrdMsg[Key]['ApiNs']
        OrdList.append(
            {
             'usr': Name, 'code': data['code'], 'CodeName': CodeName, 'local_id': data['local_id'], 'Vol': data['Vol'],
             'quotens': QuoteNs, 'apins':ApiNs, 'recvns': data['recvns'], 'sendns': data['sendns'], 'acptns': data['acptns']    
            }
        )

    dfGTData = TransFormShowData(OrdList)
    # 这里返回的是一个list
    return dfGTData.to_dict('records')  


def GetTickLevel(CYB_Dict, KCB_Dict, UpTimeDict):
    # 获取盘中价格高于20日收盘价高价 
    # 获取盘中价格dict
    Table = client_47["UST_Cloud"]["ticklevel"]

    Upper20, CYB_Dict, KCB_Dict, UpTimeDict = Get_TickLevel(Table, SymbolDict, CYB_Dict, KCB_Dict, UpTimeDict)
    return Upper20, CYB_Dict, KCB_Dict, UpTimeDict


def DeletUplimitTime():
    Table = client_47['Stock_Info']['StockFactor']

    result = Table.update_many(
        {"UplimitTime": {"$exists": True}},  # 匹配条件: UplimitTime字段
        {"$set": {"UplimitTime": 0}}         # 更新操作
    )

    print(f"StockFactor-UplimitTime批量更新完成, 匹配到 {result.matched_count} 条, 成功更新 {result.modified_count} 条")


def WriteUplimitTime(UplimitTimeDict: dict):
    # 向数据库写入涨停次数
    Table = client_47['Stock_Info']['StockFactor']

    for key, value in UplimitTimeDict.items():
        Market = '1' if key.startswith('6') else '2'
        Key = int(Market + key)
        
        update = {"$set": {"UplimitTime": value['uptimes']}}
        Table.update_one({"_id": Key}, update)


def ClearMongoDB(Table):
    if Table.estimated_document_count() > 0:
        Table.delete_many({})


def ToDownLoadJHBuy2(JHBuy2: list):
    if len(JHBuy2) <= 0:
        return
    # 向数据库写入集合买二数据
    Table = client_47['Stock_Info']['JHBuy2List']

    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    Table.insert_many(JHBuy2)


def GetJHBuy2(_Cache, Cache_dict: dict):
    # 获取集合买二量递增
    basename  = 'Stock_Info'
    tablename = 'CallauctionUplimitStock'

    VolUpList, Cache_dict = Get_JHBuy2Up(client_47, basename, tablename, SymbolDict, _Cache, Cache_dict)

    return VolUpList, Cache_dict


def GetMonitorCode(Table):
    MonitorList = GetMonitorList(Table, SymbolDict)
    return MonitorList


def GetSnapShot(ord_dict: dict):
    # 获取涨停瞬间数据
    SnapShotDict = GetUplimitSnapShot(client_47, ord_dict)

    return SnapShotDict


def GetGTData(OrdMsg_2: dict, OrdMsg_3: dict, Today: str, NameDict: dict):
    # 获取柜台数据
    basename  = "Front_Info"
    tablename = "GT_Data"

    MergDict = OrdMsg_2.copy()
    MergDict.update(OrdMsg_3)

    Table = client_47[basename][tablename]

    GTData = GetEagData(Table, MergDict, NameDict, SymbolDict)

    return GTData


def GetUsrSendOrd():
    # 获取2期用户报单数据
    basename  = 'UST_Cloud'
    tablename = 'userorder'
    SendOrdList = GetUsrSendOrdList(client_47, basename, tablename)

    return SendOrdList


def GetAllSendOrd(OrdDict: dict):
    # 获取全部用户报单数据(已筛选买入单)
    OrdDict_2, OrdDict_3, SendOrdDict = GetAllSendOrdDict(client_47, OrdDict, NameDict, SymbolDict)

    return OrdDict_2, OrdDict_3, SendOrdDict


def GetUpGradeMsg_2(OrdMsg: list, OrdDict: dict, Locat: int):
    # 获取47redis报单信息(2期)
    OrdMsg, Locat = Get_UpGrade_Msg_2(client_r_47, OrdMsg, OrdDict, Locat)

    return OrdMsg, Locat


def GetUpGradeMsg_3(OrdMsg: list, OrdDict: dict, Locat: int):
    # 获取120redis报单信息(3期)
    OrdMsg, Locat = Get_UpGrade_Msg_3(client_r_47, OrdMsg, OrdDict, Locat)

    return OrdMsg, Locat


# 获取50档/全息队列行情
def GetRedisMsg(CodeSet: set):
    # 深圳行情
    stream_name = "SZticksnap"
    KeyName = 'vol_list'
    List50dic = Get_Redis_Hq(client_r_47, CodeSet, stream_name, KeyName)
    stream_name = "SZtickstream"
    KeyName = 'vol_list'
    ListQxdic = Get_Redis_Hq(client_r_47, CodeSet, stream_name, KeyName)

    return List50dic, ListQxdic


# 清除数据库数据
def ClearDataBase(client, BaseName: str, TableNameList: list):
    for item in TableNameList:
        Table = client[BaseName][item]
        if Table.estimated_document_count() > 0:
            Table.delete_many({})


# 创建 Flask 应用实例
app = Flask(__name__)
app.secret_key = os.urandom(24)                         # 使用随机 secret_key
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,                       # 防止 XSS 窃取 Cookie
    SESSION_COOKIE_SECURE=False,                        # 开发环境 False，生产环境需设为 True（HTTPS）
    SESSION_COOKIE_EXPIRES=None,                        # Cookie 随会话结束（关闭浏览器）过期
    SESSION_COOKIE_NAME='trade_monitor_session',        # 自定义 Cookie 名，避免与其他应用冲突
    SESSION_COOKIE_SAMESITE='Lax',                      # 防止 CSRF 攻击
)

'''
    初始化各个数据,数据结构如下
    Usr_Info = {
        'admin':   {"passwd": "$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm", 'userid':1,  'permlev': 0, 'syslist': [1,2,3,4,5,6,7,8,9,10]},
        'test':    {"passwd": "$2a$10$o/MvHU3hf/SHbUs7KF6gReogQAv6Shx19N8SRZv1vLZkU7klAbJ8C", 'userid':11, 'permlev': 1, 'syslist': []},  # 空syslist,需要手动配置
        'visitor': {"passwd": "$2a$10$meE7hiWLBGk0DNG/7E4Cr.Jgoxu9BS/whxKiAoWRGByosTrykWPD.", 'userid':21, 'permlev': 2, 'syslist': []},  # 空syslist,需要手动配置
    }

    Past_Hold = [
        {'user': 'test', 'code': '000001', 'codename': '平安银行', 'vol': 1000, 'StartTime': 101110, 'EndTime': 112135, "TradeVol": 600},
    ]

    Current_Hold = [
        {'user': 'test', 'code': '000001', 'codename': '平安银行', 'vol': 3000},
    ]

    User_StrOrd = [
        {'user': 'test', 'time': '09:50:21', 'symbol': '000001', 'codename': '平安银行'}, 
    ]

    User_SellOrd = [
        {"user": 'test', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
        {"user": 'test_1', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
        {"user": 'test_2', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
        {"user": 'test_3', "time": 135218, "symbol": '000001', "codename": '平安银行',  "local_id": [100001, 100020], "vol": 32500},
    ]

    Upper20Close = [{'code': '000001', 'codename': '平安银行', 'close20': 12.21, 'Lastpr': 13.15} ]

    JHBuy2up = [
        {'code': '000001', 'codename': '平安银行', 'time': '092136','buy2vol': [1,2,3,4,5], 'buy2amt': 1234.5678, 'Is_Rise': True},
        {'code': '000002', 'codename': '万科A', 'time': '092316','buy2vol': [3,4,5,6,7], 'buy2amt': 5678.1234, 'Is_Rise': False},
    ]

    FilterUptimeDict = {
        '300803':{"code": '300803', 'codename': "指南针", "uptimes": 5, 'time': 135710, 'last_pr': 53.53},
    }

    UpRateRank_CYB = [
        {"rank": 1, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"},
    ]

    UpRateRank_KCB = [
        {"rank": 1, "code": "600000", "codename": "浦发银行", "uprate_1min": "2.7%", "uprate_3min": "0.7%", "uprate_5min": "3.7%"}
    ]

    UpRateRank = {
        "CYB": UpRateRank_CYB, 
        "KCB": UpRateRank_KCB
    }

    Rank = [
        {"002436-093541": {'ust':3356256, 'rem': 3356248, 'lc':3356259, 'rem2': 3356261}},
    ]

    UplimitSnapShot = {
        "001257-093230": {'VolList': [1, 2, 3, 4, 5, 6, 7], "user1": [1, 2], "user2": [3, 6] },
    }

    OrdMsg = [
        {'code': '000001', 'CodeName': '平安银行', 'local_id': 100001, 'vol': 5000, 'state': '已报', 'stg_name': 'B1Vol', 
        'clx_stg': 'B1AMT', 'usr': 'test', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
    ]

    GTDataList = [
        {'usr': '昊阳3号', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
        'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 631, '回报时间': 2.256},
    ]

    StockListLen = {"Ver2": 0, "Ver3": 0}

'''
'''
    样例数据,后期优化
'''
AccInfo = {
    9: "UST",
    8: "LC" ,
    7: "苏劲",
    10: "wyy",
    6: "何晓凤",
    3: "付广南",
    1: "测试",
}

OrdMsgInLine = {
    "000001" : {'name': '平安银行',
                'canceloff': False,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[188, 216]},
                    {'sysid': 3, 'usr': '苏劲', 'vol':[171, 562]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[324, 845]},
                    {'sysid': 2, 'usr': 'LC', 'vol':[842, 1168]}
                ],
                'List50': [random.randint(1, 10000) for _ in range(50)],
                'QxList': [random.randint(1, 10000) for _ in range(200)],
              },
    "000063" : {'name': '中兴通讯', 
                'canceloff': True,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[8, 21]},
                    {'sysid': 2, 'usr': 'LC', 'vol':[121, 132]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[52, 865]},
                ],
                'List50': [random.randint(1, 10000) for _ in range(50)],
                'QxList': [random.randint(1, 10000) for _ in range(200)],
              },
    "300345" : {'name': '华民股份', 
                'canceloff': False,
                'UsrList': [
                    {'sysid': 1, 'usr': 'UST', 'vol':[18, 521]},
                    {'sysid': 2, 'usr': 'LC', 'vol':[321, 132]},
                    {'sysid': 4, 'usr': '何晓凤', 'vol':[352, 865]},
                ],
                'List50': [random.randint(1, 10000) for _ in range(50)],
                'QxList': [random.randint(1, 10000) for _ in range(200)],
              },
}

TradeHold = [
    {'sysid': 3, "usr": "苏劲",  "code": "300902", "codename": "国安达", 'sellable': 26100, 'curvol': 26100, 
    'value': 90.25, 'cost': 10.59, 'profit': 610000.00, 'off': True, 'uplimit': 15.21, 'downlimit': 13.32},
    {'sysid': 3, "usr": "苏劲",  "code": "601788", "codename": "光大证券", 'sellable': 0, 'curvol': 12900, 
    'value': 255.12, 'cost': 120.78, 'profit': -12614.91, 'off': False, 'uplimit': 19.18, 'downlimit': 16.54},
    {'sysid': 1, "usr": "UST",  "code": "002190", "codename": "成飞集成", 'sellable': 54000, 'curvol': 84000, 
    'value': 2020.16, 'cost': 48.79, 'profit': -17.60, 'off': False, 'uplimit': 48.79, 'downlimit': 45.32},
    {'sysid': 1, "usr": "UST", 'code': '300649', 'codename': "杭州园林", 'sellable': 159300, 'curvol': 174600, 
    'value': 32.68512, 'cost': 18.24, 'profit': 84506.39, 'off': False, 'uplimit': 21.32, 'downlimit': 18.57},
    {'sysid': 5, "usr": "何晓凤",  "code": "300902", "codename": "中油资本", 'sellable': 120900, 'curvol': 120900, 
    'value': 79, 'cost': 4.58, 'profit': 890000.00, 'off': False, 'uplimit': 9.88, 'downlimit': 7.56},
    {'sysid': 6, "usr": "测试",  "code": "002685", "codename": "华东重机", 'sellable': 34400, 'curvol': 34400, 
    'value': 29.11125698, 'cost': 8.62, 'profit': -18.15, 'off': False, 'uplimit': 8.62, 'downlimit': 6.15},
    {'sysid': 2, "usr": "LC",  "code": "600050", "codename": "中国联通", 'sellable': 73200, 'curvol': 73200, 
    'value': 46.51, 'cost': 5.89, 'profit': 34404.52, 'off': False, 'uplimit': 8.45, 'downlimit': 6.88},
]

UsrAsset = [
    {'sysid': 1, "usr": "UST", "SZtotal": 1473, "SZava": 1065, "SHtotal": 0, "SHava": 0},
    {'sysid': 2, "usr": "LC", "SZtotal": 417, "SZava": 236, "SHtotal": 0, "SHava": 0},
    {'sysid': 3, "usr": "苏劲", "SZtotal": 1286, "SZava": 3, "SHtotal": 253, "SHava": 3},
    {'sysid': 4, "usr": "wyy", "SZtotal": 5, "SZava": 5, "SHtotal": 3, "SHava": 0},
    {'sysid': 5, "usr": "何晓凤", "SZtotal": 1744, "SZava": 0, "SHtotal": 2, "SHava": 2},
    {'sysid': 6, "usr": "测试", "SZtotal": 14, "SZava": 10, "SHtotal": 16, "SHava": 16},
]

BuyOrdinList = [
    # {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已报", "price": 11.84, "local_id": '100012'},
    # {'sysid': 2, "usr": "LC", "code": "600000", "codename": "浦发银行", "vol": 2000, 'tradevol': 0, 'notradevol': 2000, "state": "已报", "price": 12.56, "local_id": '100016'},
    # {'sysid': 3, "usr": "苏劲", "code": "000001", "codename": "平安银行", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已报", "price": 11.84, "local_id": '100018'},
    # {'sysid': 5, "usr": "何晓凤", "code": "600000", "codename": "浦发银行", "vol": 6000, 'tradevol': 2000, 'notradevol': 4000, "state": "部分成交", "price": 12.56, "local_id": '100026'},
]

BuyOrdnotCancel = [
    # {'sysid': 1, "usr": "UST", "code": "000001", "codename": "平安银行", "vol": 1000, "tradevol": 1000, 'notradevol': 0, 'state': "全部成交", "price": 12.56, "local_id": '100012'},
    # {'sysid': 2, "usr": "LC", "code": "300542", "codename": "新晨科技", "vol": 2000, 'tradevol': 1200, 'notradevol': 800, 'state': "部成部撤", "price": 26.30, "local_id": '100018'},
    # {'sysid': 3, "usr": "苏劲", "code": "688788", "codename": "科思科技", "vol": 3000, 'tradevol': 0, 'notradevol': 3000, 'state': "已撤", "price": 73.98, "local_id": '100128'},
    # {'sysid': 5, "usr": "何晓凤", "code": "002953", "codename": "日丰股份", "vol": 5000, 'tradevol': 0, 'notradevol': 5000, "state": "已拒绝", "price": 12.61, "local_id": '1000252'},
]

SellOrdinList = []
SellOrdnotCancel = []

MsgList = [
    {"time": "20240520 09:30:12", "content": "平安银行(000001)委托单已报", "type": "info", "syslist":[1,2,3,5]},
    {"time": "20240520 09:35:45", "content": "中国联通(600050)部分成交", "type": "success", "syslist":[2,3,6]},
    {"time": "20240520 10:10:23", "content": "科思科技(688788)委托单已撤", "type": "warning", "syslist":[1,3,5]},
    {"time": "20240520 11:20:56", "content": "日丰股份(002953)委托单已拒绝", "type": "error", "syslist":[1,2,4,6]},
]

Usr_Info          = {}
SymbolDict        = {}
NameDict          = {}
AccNameDict       = {}

Past_Hold         = []
Current_Hold      = []
User_StrOrd       = []
BoardData         = {
    b'config'     : {},
    b'log'        : [], 
    b'position'   : {"PastHold": {}, "Hold": {}},
    b'asset'      : [],
    b'order'      : {},
    b'user_log'   : [],
}
User_SellOrd      = []
OrdMsg            = []
Upper20Close      = []
JHBuy2up          = {}
UplimitSnapShot   = {}
Rank              = []
UpRateRank        = {}
MonitorList       = []
FilterUptimeDict  = {}
StockListLen      = {"Ver2": 0, "Ver3": 0}


# 初始化配置参数
_config = './config.ini'
sec = 'main'
conf = configparser.ConfigParser()
conf.read(_config)
try:
    Test = bool(conf.get(sec, "Is_Test"))
except Exception as e:
    Test = False
IsTest = Test

# 连接到 47-MongoDB
mongo_sec = 'mongo-47'
client_47 = MongoLogin(_config, mongo_sec)

# 连接到 47-redis
redis_sec = 'redis-47'
client_r_47 = RedisLogin(_config, redis_sec)
# 连接到 120-redis
redis_sec_16380 = 'redis-47-16380'
client_r_16380 = RedisLogin(_config, redis_sec_16380)
# 连接到 redis-5-26380
#redis_sec_26380 = 'redis-5-26380'
#client_r_26380 = RedisLogin(_config, redis_sec_26380)

# 初始化用户列表/股票列表/20日收高以及用户Name
Usr_Info   = GetUsrInfo(client_47["Front_Info"]["Usr_Info"])
SymbolDict = GetSymbolDict(client_47["Stock_Info"]['StockFactor'])
AccNameDict, NameDict = GetNameDict(client_47["Front_Info"]["CustomList"])


def init_stream_group():
    try:
        client_r_16380.xgroup_create(
            name='usr_log',
            groupname='stg_group',
            id='$',
            mkstream=True
        )
        
        print("consumer group 创建成功")
    except redis.exceptions.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


# 更新股票列表/20日收高以及用户name
def update_basedata():
    global Usr_Info
    global SymbolDict
    global NameDict
    global AccNameDict
    now = datetime.now()
    while True:
        Usr_Info   = GetUsrInfo(client_47["Front_Info"]["Usr_Info"])
        SymbolDict = GetSymbolDict(client_47["Stock_Info"]['StockFactor'])
        AccNameDict, NameDict = GetNameDict(client_47["Front_Info"]["CustomList"])

        _start = datetime(now.year, now.month, now.day, 9,  10)         # 设置交易时间
        _end   = datetime(now.year, now.month, now.day, 15, 35)
        if now > _start and now < _end:
            time.sleep(120)
        else:
            time.sleep(30 * 60)

        now = datetime.now()
        

def UpdateBoardData():
    global BoardData
    global Past_Hold
    global Current_Hold
    global User_StrOrd
    global UplimitSnapShot
    global OrdMsg
    global GTDataList

    UplimitSnapShot = {
        # "key1": {"VolList": [1, 2, 3, 4, 5, 6, 7], "user1": [1, 2], "user2": [3, 6]}
    }
    GTDataList = [
        # {'usr': '昊阳3号_苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
        # 'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 635, '回报时间': 2.256},
    ]
    
    OrdMsg       = []
    UsrOrdDict   = {}
    MongoOrd_2   = {}
    MongoOrd_3   = {}

    OrdMsg_2     = {}
    OrdMsg_3     = {}
    RedisLocat_2 = 0
    RedisLocat_3 = 0

    now   = datetime.now()
    Today = now.strftime("%Y%m%d")
    # 初始化redis列表位置
    stream_id = 0
    while True:
        if Today != now.strftime("%Y%m%d"):
            # 跨天数据全部清零
            Past_Hold       = []
            Current_Hold    = []
            User_StrOrd     = []
            UplimitSnapShot = {}
            GTDataList      = []
            OrdMsg          = []
            UsrOrdDict      = {}
            MongoOrd_2      = {}
            MongoOrd_3      = {}

            OrdMsg_2        = {}
            OrdMsg_3        = {}
            RedisLocat_2    = 0
            RedisLocat_3    = 0
            stream_id       = 0

            BoardData         = {
                b'config'     : {},
                b'log'        : [], 
                b'position'   : {"PastHold": {}, "Hold": {}},
                b'asset'      : [],
                b'order'      : {},
            }

            Today = now.strftime("%Y%m%d")
        else:
            # 3期新中台数据拆分
            stream_id, BoardData = GetBoardData(stream_id, BoardData)

        # 更新昨仓成交时间数据
        Past_Hold = GetPastHold(BoardData[b'position']["PastHold"])
        # 更新今仓+昨仓成交量数据
        Current_Hold = GetHold(BoardData[b'position']["Hold"])
        # 更新用户策略数据
        User_StrOrd = Get_UsrBuyStrCode(BoardData[b'config'], SymbolDict)

        # 更新所有用户报单mongo数据
        MongoOrd_2, MongoOrd_3, UsrOrdDict = GetAllSendOrd(BoardData[b'order'])

        # 更新涨停股票切片
        UplimitSnapShot = GetSnapShot(UsrOrdDict)

        # 更新订单详细数据/更新用户始发参数(redis增量读取)
        OrdMsg_2, RedisLocat_2 = GetUpGradeMsg_2(OrdMsg_2, MongoOrd_2, RedisLocat_2)
        OrdMsg_3, RedisLocat_3 = GetUpGradeMsg_3(OrdMsg_3, MongoOrd_3, RedisLocat_3)

        # 所有订单明细数据List
        OrdMsg = list(OrdMsg_2.values()) + list(OrdMsg_3.values())

        # 获取当天柜台数据
        GTDataList = GetGTData(OrdMsg_2, OrdMsg_3, Today, NameDict)

        _start = datetime(now.year, now.month, now.day, 9,  10)         # 设置交易时间
        _end   = datetime(now.year, now.month, now.day, 15, 35)
        if now > _start and now < _end:
            time.sleep(3)
        else:
            time.sleep(5 * 60)


# def update_snapshot():
#     global UplimitSnapShot
#     global OrdMsg
#     global GTDataList

#     UplimitSnapShot = {
#         # "key1": {"VolList": [1, 2, 3, 4, 5, 6, 7], "user1": [1, 2], "user2": [3, 6]}
#     }
#     GTDataList = [
#         # {'usr': '昊阳3号_苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
#         # 'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 635, '回报时间': 2.256},
#     ]
    
#     OrdMsg       = []
#     UsrOrdDict   = {}
#     MongoOrd_2   = {}
#     MongoOrd_3   = {}

#     OrdMsg_2     = {}
#     OrdMsg_3     = {}
#     RedisLocat_2 = 0
#     RedisLocat_3 = 0

#     now = datetime.now()                                             # 获取当前时间
#     Today = now.strftime("%Y%m%d")                                   # 获取当前日期

#     while True:
#         # 更新所有用户报单mongo数据
#         MongoOrd_2, MongoOrd_3, UsrOrdDict = GetAllSendOrd()

#         # 更新订单详细数据/更新用户始发参数(redis增量读取)
#         OrdMsg_2, RedisLocat_2 = GetUpGradeMsg_2(OrdMsg_2, MongoOrd_2, RedisLocat_2)
#         OrdMsg_3, RedisLocat_3 = GetUpGradeMsg_3(OrdMsg_3, MongoOrd_3, RedisLocat_3)

#         # 更新涨停股票切片
#         UplimitSnapShot = GetSnapShot(UsrOrdDict)
#         # 集合订单数据List
#         OrdMsg = list(OrdMsg_2.values()) + list(OrdMsg_3.values())

#         # 获取当天柜台数据
#         GTDataList = GetGTData(OrdMsg_2, OrdMsg_3, Today, NameDict)

#         # 判断是否跨天,跨天则清除缓存
#         if now.strftime("%Y%m%d") != Today:
#             RedisLocat_2    = 0
#             RedisLocat_3    = 0
#             UsrOrdDict      = {}
#             MongoOrd_2      = {}
#             MongoOrd_3      = {}
#             OrdMsg_2        = []
#             OrdMsg_3        = []
#             OrdMsg          = []
#             UplimitSnapShot = {}
#             GTDataList      = []

#             Today = now.strftime("%Y%m%d")

#         time.sleep(NotTrade_Interval)
#         now = datetime.now()                              # 刷新时间


# 更新高于20日收盘高价价股票\沪深涨幅排名\涨停次数
def update_upper20close():
    global Upper20Close
    global UpRateRank
    global FilterUptimeDict
    # 获取当前时间/日期
    now = datetime.now()
    Today = now.strftime("%Y%m%d")

    Upper20Close = []

    # 数据结构见"涨幅排名输出"
    UpRateRank_CYB = [
        # {"rank": 1, "code": "300001", "codename": "特锐德", "uprate_1min": "1.5%", "uprate_3min": "2.5%", "uprate_5min": "3.5%"}
    ]

    UpRateRank_KCB = [
        # {"rank": 1, "code": "600000", "codename": "浦发银行", "uprate_1min": "2.7%", "uprate_3min": "0.7%", "uprate_5min": "3.7%"}
    ]
    
    UpRateRank = {
        "CYB": UpRateRank_CYB, 
        "KCB": UpRateRank_KCB
    }

    # 创业板各股dict并给涨幅赋初值,格式见数据结构"涨幅排名数据"
    CYB_PriceDict = {}
    KCB_PriceDict = {}

    # 涨停次数dict
    UpTimesDict      = {
    }
    FilterUptimeDict = {
        # '300803':{"code": '300803', 'codename': "指南针", "uptimes": 5, 'time': 135710, 'last_pr': 53.53},
        # '600598':{"code": '600598', 'codename': "北大荒", "uptimes": 7, 'time': 135710, 'last_pr': 18.98},
        # '600358':{"code": '600358', 'codename': "ST联合", "uptimes": 10, 'time': 135710, 'last_pr': 4.30},
        # '002141':{"code": '002141', 'codename': "*ST贤丰", "uptimes": 8, 'time': 135710, 'last_pr': 1.75}
    }

    while True:
        _start = datetime(now.year, now.month, now.day, 9, 12)        # 设置交易时间
        _end   = datetime(now.year, now.month, now.day, 15,10)

        Upper20Close, CYB_PriceDict, KCB_PriceDict, UpTimesDict = GetTickLevel(CYB_PriceDict, KCB_PriceDict, UpTimesDict)

        UpRateRank_CYB = GetUpRateRank(CYB_PriceDict, SymbolDict)
        UpRateRank_KCB = GetUpRateRank(KCB_PriceDict, SymbolDict)

        UpRateRank = {
            "CYB": UpRateRank_CYB, 
            "KCB": UpRateRank_KCB,
        }

        # 判断是否在交易时间
        if now.strftime("%Y%m%d") != Today:
            # 清除缓存
            CYB_PriceDict    = {}
            KCB_PriceDict    = {}
            UpRateRank_CYB   = []
            UpRateRank_KCB   = []
            UpTimesDict      = {}
            FilterUptimeDict = {}
            # 清除涨停次数
            DeletUplimitTime()
            # 更新日期
            Today = now.strftime("%Y%m%d")
        else:
            if now > _start and now < _end: 
                for key, value in UpTimesDict.items():
                    if value['uptimes'] >= 3:
                        FilterUptimeDict[key] = value

                if len(FilterUptimeDict) > 0 and not IsTest:
                    # 非测试版向数据库写入涨停次数
                    WriteUplimitTime(FilterUptimeDict)

                time.sleep(LastPr_Interval)
            else:
                time.sleep(NotTrade_Interval)

        now = datetime.now()


# 更新集合买二价递增股票
def update_jhbuy2():
    global JHBuy2up
    # 获取当前时间/日期
    now = datetime.now()
    Today = now.strftime("%Y%m%d")

    JHBuy2up = []
    _Cache_Dict = {}
    # 当天是否更新集合买二数据
    UpdateJHBuy2 = False

    while True:
        _start   = datetime(now.year, now.month, now.day,  9, 12)        # 设置交易时间
        _end     = datetime(now.year, now.month, now.day,  9, 35)

        _Cache   = datetime(now.year, now.month, now.day,  9, 16, 29)    # 设置缓存时间

        JHBuy2up, _Cache_Dict = GetJHBuy2(_Cache, _Cache_Dict)
        
        # 判断是否跨天,跨天则清除缓存
        if now.strftime("%Y%m%d") != Today:
            # 清除缓存/清除现有list
            _Cache_Dict = {}
            JHBuy2up = []
            # 清除集合买二库
            ClearMongoDB(client_47['Stock_Info']['JHBuy2List'])
            # 重置更新集合买二状态
            UpdateJHBuy2 = False
            # 更新日期
            Today = now.strftime("%Y%m%d")
        else:
            # 判断是否在交易时间
            if now > _start and now < _end:
                time.sleep(JH_Buy2_Interval)
            else:
                if not UpdateJHBuy2 and now > _end and not IsTest:
                    # 非测试版如果当天集合结束后并没有写入过集合买二数据, 则将集合数据写入数据库
                    ToDownLoadJHBuy2(JHBuy2up)
                    UpdateJHBuy2 = True
                
                time.sleep(NotTrade_Interval)

        now = datetime.now()


# 更新策略信息
def update_monitorcode():
    global MonitorList

    # 获取当前时间/日期
    now = datetime.now()
    Today = now.strftime("%Y%m%d")

    MonitorList = []
    Table = client_47['Front_Info']['MonitorCode']
    while True:
        # 跨天清空缓存
        if now.strftime("%Y%m%d") != Today:
            MonitorList = []
            # 清空数据库
            ClearMongoDB(Table)
            # 更新日期
            Today = now.strftime("%Y%m%d")
        else:
            MonitorList = GetMonitorCode(Table)

        now = datetime.now()
        time.sleep(MonitorCode_Interval)


def update_rank():
    global Rank
    # # 模拟Rank
    Rank = [
        # {"002436-093541": {"ust":3356256, 'rem': 3356248, "lc":3356259}},
        # {"002622-102135": {"ust":8356211, 'rem': 8356261, "lc":8356235}}
    ]

    # 程序运行时缓存当天已报单dict,避免重启导致数据丢失
    UST_OrdDict  = {}
    SJ_OrdDict   = {}
    YF1_OrdDict  = {}
    HXF_OrdDict  = {}
    # 2期用户报单数据
    UsrOrdList_2 = []
    
    # 获取当前时间
    now = datetime.now()

    while True:
        _Refresh = datetime(now.year, now.month, now.day, 23, 45)        # 设置清除缓存时间

        # 更新2期用户报单
        UsrOrdList_2 = GetUsrSendOrd()
        # 更新排名函数,并缓存各用户报单
        Rank, UST_OrdDict, SJ_OrdDict, YF1_OrdDict, HXF_OrdDict = GetRank(UsrOrdList_2, UST_OrdDict, SJ_OrdDict, YF1_OrdDict, HXF_OrdDict)

        # 判断是否刷新缓存
        if now > _Refresh:
            UST_OrdDict = {}
            SJ_OrdDict  = {}
            YF1_OrdDict = {}
            HXF_OrdDict = {}
        
        time.sleep(Rank_Inerval)
        now = datetime.now()                                # 刷新时间


# 全局变量：跟踪上传任务状态（线程安全）
upload_lock  = threading.Lock()  # 确保上传操作的线程安全
task_lock    = threading.Lock()  # 保护upload_tasks的线程锁
upload_tasks = {}


# 更新代码表
def update_stocklist():
    global StockListLen

    now = datetime.now()                                             # 获取当前时间
    Today = now.strftime("%Y%m%d")                                   # 获取当前日期

    while True:
        # 判断是否跨天,跨天则清除缓存
        if now.strftime("%Y%m%d") != Today:
            TableNameList = ['StockList_2', 'StockList_3']
            ClearDataBase(client_47, 'Stock_Info', TableNameList)

            Today = now.strftime("%Y%m%d")
        else:
            with upload_lock:
                StockListLen['Ver2'] = client_47['Stock_Info']['StockList_2'].count_documents({})
                StockListLen['Ver3'] = client_47['Stock_Info']['StockList_3'].count_documents({})

        time.sleep(StockList_Interval)
        now = datetime.now()


def update_ordmsginline():
    return OrdMsgInLine

def update_tradehold():
    return TradeHold

def update_usrasset():
    return UsrAsset

def update_msglist():
    return MsgList


'''
    启动更新数据的线程
    页面上需要更新的数据,分多个线程进行更新
'''
threads = [
    # 线程1 更新基础数据(股票名称字典/20日收高/用户名称字典)
    threading.Thread(target=update_basedata),
    # 线程2 盘中看板数据线程,包含昨仓,今仓,启动策略信号,订单
    threading.Thread(target=UpdateBoardData),
    # 线程5 更新高于20日收/涨幅排名/涨停次数
    threading.Thread(target=update_upper20close),
    # 线程6 更新集合买二量
    threading.Thread(target=update_jhbuy2),
    # 线程7 更新策略信号
    threading.Thread(target=update_monitorcode),
    # 线程8 更新二期用户报单&排名线程
    threading.Thread(target=update_rank),
    # 线程9 更新所有用户排单及涨停队列
    # threading.Thread(target=update_snapshot),
    # 线程10 更新用户上传代码表
    threading.Thread(target=update_stocklist),

    # 以下是交易监控线程
    # 线程1：用户可撤单列表/买卖委托
    threading.Thread(target=update_ordmsginline),
    # 线程2：交易用户持仓
    threading.Thread(target=update_tradehold),
    # 线程3: 交易用户资金
    threading.Thread(target=update_usrasset),

    # 以下是客户消息列表线程
    # 线程1 更新消息列表
]


# 启动各个线程
for thread in threads:
    thread.daemon = True
    thread.start()


# ---------------------- 在线用户管理（支持多点登录监控） ----------------------
# 在线用户字典：key=会话ID，value=用户信息（线程安全）
online_users = {}
online_users_lock = threading.Lock()  # 保护在线用户列表的线程锁

def clean_expired_online_users():
    """定期清理过期会话(30分钟未活动),避免内存泄漏"""
    expiration = timedelta(minutes=30).total_seconds()  # 过期阈值
    while True:
        current_time = time.time()
        with online_users_lock:
            # 筛选过期会话ID
            expired_sessions = [
                sid for sid, info in online_users.items()
                if current_time - info['last_active_time'] > expiration
            ]
            # 移除过期用户
            for sid in expired_sessions:
                del online_users[sid]
        time.sleep(300)  # 每5分钟检查一次


# ---------------------- 登录验证装饰器 ----------------------
def login_required_with_activity(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'username' not in session:
            return redirect(url_for('login'))
        
        # 获取会话ID的正确方式 - 通过配置获取Cookie名称
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
        session_id = request.cookies.get(cookie_name)
        
        if session_id:
            current_time = time.time()
            with online_users_lock:
                if session_id in online_users:
                    online_users[session_id]['last_active_time'] = current_time
        
        return f(*args, **kwargs)
    return decorated


# ---------------------- 登录路由 ----------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        error_msg = session.pop('error_msg', None)
        return render_template('login.html', error_msg=error_msg)
    
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()
    error_msg = ""

    user_data = None
    if username in Usr_Info.keys():
        user_data = Usr_Info[username]
    
    if not user_data:
        error_msg = "用户不存在"
    else:
        if not bcrypt.checkpw(password.encode('utf-8'), user_data['passwd'].encode('utf-8')):
            error_msg = "密码错误"
        else:
            # 登录成功，初始化会话
            session['username'] = username
            session['userid'] = user_data['userid']
            session['permlev'] = user_data['permlev']
            session.permanent = True
            
            # 获取会话ID并记录在线用户
            cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
            session_id = request.cookies.get(cookie_name)
            
            if session_id:  # 确保会话ID存在
                client_ip = request.remote_addr
                login_time = time.time()
                with online_users_lock:
                    online_users[session_id] = {
                        'username': username,
                        'userid': user_data['userid'],
                        'login_time': login_time,
                        'last_active_time': login_time,
                        'ip': client_ip
                    }
            
            return redirect(url_for('index'))

    session['error_msg'] = error_msg
    return redirect(url_for('login'))


# ---------------------- 2. 主界面路由 ----------------------
@app.route('/')
@login_required_with_activity  # 验证登录+更新活动时间
def index():
    # 1. 获取当前用户完整信息
    current_username = session['username']
    current_user = Usr_Info[current_username]  # 从用户字典中获取当前用户数据
    user_syslist = current_user.get('syslist', [])  # 读取当前用户的syslist
    IsConfig = 1 if len(user_syslist) > 0 else 0    # 1=已配置，0=未配置

    # 2. 过滤所有数据（仅保留当前用户有权限的记录）
    ord_msg_inline_data = {}
    for code, ord_info in OrdMsgInLine.items():
        # 检查该股票是否有用户有权限的Usr记录
        has_perm = any(sysid in user_syslist for sysid in ord_info['UsrList'])
        if has_perm:
            ord_msg_inline_data[code] = ord_info

    # - 持仓数据：TradeHold（按sysid过滤）
    trade_hold_data = [item for item in update_tradehold() if item['sysid'] in user_syslist]
    
    # - 用户信息数据：UsrAsset（按sysid过滤）
    usr_asset_data = [item for item in update_usrasset() if item['sysid'] in user_syslist]
    
    # - 买委托数据：BuyOrdinList + BuyOrdnotCancel（按sysid过滤）
    buy_ordin_all = BuyOrdinList + BuyOrdnotCancel
    buy_ordin_data = [item for item in buy_ordin_all if item['sysid'] in user_syslist]
    
    # - 卖委托数据：SellOrdinList + SellOrdnotCancel（按sysid过滤）
    sell_ordin_all = SellOrdinList + SellOrdnotCancel
    sell_ordin_data = [item for item in sell_ordin_all if item['sysid'] in user_syslist]
    
    # - 消息列表：MsgList（syslist与用户syslist有交集）
    msg_list_data = [
        item for item in update_msglist() 
        if any(sysid in user_syslist for sysid in item['syslist'])
    ]

    # print(f"PastHoldListLen = {len(list(BoardData[b'position']['PastHold'].values()))}")

    return render_template('index_layout.html',
                           usr_info       = Usr_Info,
                           acc_info       = AccInfo,
                           username       = session['username'],
                           userid         = session['userid'],
                           permlev        = session['permlev'],          # 登录校验部分
                           
                           syslist        = user_syslist,                # 传递当前用户的账户列表
                           isconfig       = IsConfig,                    # 传递配置状态（用于前端提示）
 
                           # 新增过滤后的数据
                           ord_msg_inline = ord_msg_inline_data,         # 撤单界面数据
                           trade_hold     = trade_hold_data,             # 持仓数据
                           usr_asset      = usr_asset_data,              # 用户信息数据
                           buy_ordin      = buy_ordin_data,              # 买委托数据
                           sell_ordin     = sell_ordin_data,             # 卖委托数据
                           msg_list       = msg_list_data,               # 消息列表数据

                           ord_msg        = OrdMsg,
                           past_hold      = Past_Hold,
                           hold           = Current_Hold,
                           userord        = User_StrOrd,
                           byd20close     = Upper20Close,
                           jhup           = JHBuy2up,
                           rank           = Rank,
                           snap_dict      = UplimitSnapShot,
                           monitocode     = MonitorList,
                           gtdata         = GTDataList,
                           upraterank     = UpRateRank,
                           UplimitNum     = FilterUptimeDict,
                           stocklist      = StockListLen,
                        )


# ---------------------- 3. 登出路由 ----------------------
@app.route('/logout')
def logout():
    if 'username' in session:
        # 获取当前会话ID并从在线用户列表中移除
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
        session_id = request.cookies.get(cookie_name)
        
        if session_id:
            with online_users_lock:
                if session_id in online_users:
                    del online_users[session_id]
    session.clear()
    return redirect(url_for('login'))


# ---------------------- 3.在线用户查询接口(管理员专用 permlev=0可查) ----------------------
@app.route('/get_online_users')
@login_required_with_activity
def get_online_users():
    # 仅管理员(permlev=0)可查看在线用户
    if session['permlev'] != 0:
        return jsonify({"status": "error", "msg": "权限不足"}), 403
    
    # 格式化在线用户数据（时间戳转可读格式）
    with online_users_lock:
        formatted_users = [
            {
                '会话ID': sid,
                '用户名': info['username'],
                '用户ID': info['userid'],
                '登录IP': info['ip'],
                '登录时间': datetime.fromtimestamp(info['login_time']).strftime('%Y-%m-%d %H:%M:%S'),
                '最后活动时间': datetime.fromtimestamp(info['last_active_time']).strftime('%Y-%m-%d %H:%M:%S')
            }
            for sid, info in online_users.items()
        ]
    
    return jsonify({
        "status": "success",
        "在线用户数": len(formatted_users),
        "在线用户列表": formatted_users
    })


# ---------------------- 4.用户配置路由 --------------------
@app.route('/update-user-config', methods=['POST'])
@login_required_with_activity
def update_user_config():
    try:
        data = request.get_json()
        new_syslist = data.get('syslist', [])
        
        # 验证syslist中的值是否有效
        valid_ids = AccInfo.keys()
        for id in new_syslist:
            if id not in valid_ids:
                return jsonify({'success': False, 'message': f'无效的ID: {id}'})
        
        # 更新用户信息中的syslist
        username = session['username']
        if username in Usr_Info.keys():
            Usr_Info[username]['syslist'] = new_syslist
                
        
        # 如果需要持久化存储，可以在这里添加保存到数据库的逻辑
        
        return jsonify({'success': True, 'message': '配置已更新'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    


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

# 路由5 统计用户报撤单信息
@app.route('/get_ord_msg')
def get_ord_msg():
    return jsonify(OrdMsg)

# 路由6 统计当前价格高于20日收
@app.route('/get_last_20_high')
def get_last_20_high():
    return jsonify(Upper20Close)

# 路由7 集合买二量递增
@app.route('/get_jhbuy2_up')
def get_jhbuy2_up():
    return jsonify(JHBuy2up)

# 路由8 更新涨停瞬间数据
@app.route('/get_uplimit_snapshot')
def get_uplimit_snapshot():
    return jsonify(UplimitSnapShot)

# 路由9 更新排名数据
@app.route('/get_rank')
def get_rank():
    return jsonify(Rank)

# 路由10 更新沪深涨幅榜数据
@app.route('/get_upraterank')
def get_upraterank():
    return jsonify(UpRateRank)

# 路由11 更新策略信息
@app.route('/get_monitorcode')
def get_monitorcode():
    return jsonify(MonitorList)

# 路由11 更新涨停次数
@app.route('/get_uplimitnum')
def get_uplimitnum():
    return jsonify(FilterUptimeDict)

#路由12 更新柜台数据
@app.route('/get_gtdata')
def get_gtdata():
    return jsonify(GTDataList)

# 路由13 更新mongod-stocklist数据库状态
@app.route('/updateStockList')
def update_stock_list():
    return jsonify(StockListLen)

# 路由14 更新上传代码表结果msg
@app.route('/upload', methods=['POST'])
def upload_file():
    """处理文件上传"""
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "未找到文件"})
    
    file = request.files['file']
    period = request.form.get('period')
    
    if not period or period not in ['2期', '3期']:
        return jsonify({"success": False, "message": "无效的按钮"})
    
    if file.filename == '':
        return jsonify({"success": False, "message": "未选择文件"})
    
    if file and file.filename.endswith('.csv'):
        try:
            # 读取文件内容，尝试支持多种编码
            file_binary = BytesIO(file.stream.read())
            try:
                df = pd.read_csv(file_binary, encoding='gbk')
            except UnicodeDecodeError:
                file_binary.seek(0)  # 重置文件指针
                df = pd.read_csv(file_binary, encoding='utf-8')
            
            # 生成唯一任务ID
            task_id = str(uuid.uuid4())
            # 初始化任务状态
            with task_lock:
                upload_tasks[task_id] = {
                    'status': 'processing',
                    'message': f"{period}代码表正在上传处理中"
                }
            
            # 处理CSV文件（带任务ID跟踪）
            def process_and_update(task_id):
                with upload_lock:  # 确保与更新线程互斥
                    success, message = process_csv_file(period, df)
                # 更新任务状态
                with task_lock:
                    if success:
                        upload_tasks[task_id] = {
                            'status': 'success',
                            'message': message
                        }
                    else:
                        upload_tasks[task_id] = {
                            'status': 'failure',
                            'message': message
                        }
                # 30秒后清理任务（避免内存泄漏）
                threading.Timer(30, lambda: upload_tasks.pop(task_id, None)).start()
            
            threading.Thread(target=process_and_update, args=(task_id,)).start()
            return jsonify({
                "success": True, 
                "task_id": task_id,
                "message": "文件上传中，请稍候..."
            })
        except Exception as e:
            return jsonify({"success": False, "message": f"上传失败: {str(e)}"})
    else:
        return jsonify({"success": False, "message": "请上传CSV格式的文件"})
    
# 路由15 代码表上传任务状态
@app.route('/get_upload_status/<task_id>')
def get_upload_status(task_id):
    with task_lock:
        if task_id in upload_tasks:
            return jsonify(upload_tasks[task_id])
        else:
            return jsonify({
                'status': 'invalid', 
                'message': '任务ID不存在'
            })


# 全局变量：保存当天所有已消费的消息
today_consumed_msgs = []
today_consumed_codes = []
today_date = None
today_history_loaded = False  # 标记当天历史消息是否已加载过，避免重复加载
# mp_inst Stream 缓存
mp_inst_cached_ids = set()
mp_inst_cached_date = None
mp_inst_raw_entries  = []  
@app.route('/get_stg_log')
def get_stg_log():
    global today_consumed_msgs, today_consumed_codes, today_date, today_history_loaded
    global mp_inst_cached_ids, mp_inst_cached_date, mp_inst_raw_entries
    stream_key = "usr_log"
    group_name = "dyjgroup"
    consumer_name = "consumer1"

    now = datetime.now()
    today_str = now.strftime("%Y%m%d 000000")
    fmt = "%Y%m%d %H%M%S"
    dt = datetime.strptime(today_str, fmt)
    today_zero_ts = int(dt.timestamp())

    if today_date != today_str:
        today_consumed_msgs = []
        today_consumed_codes = []
        today_date = today_str
        today_history_loaded = False

    try:
        try:
            client_r_16380.xgroup_create(
                name=stream_key,
                groupname=group_name,
                id="0",
                mkstream=True
            )
        except Exception as e:
            if "BUSYGROUP" not in str(e):
                raise e

        if not today_history_loaded:
            min_id = str(today_zero_ts * 1000) + "-0"
            history_entries = client_r_16380.xrange(stream_key, min=min_id, max="+")
            existing_set = set()
            for msg_id, msg_data in history_entries:
                for field_key, field_value in msg_data.items():
                    try:
                        decoded = field_value.decode('utf-8') if isinstance(field_value, bytes) else field_value
                        data = json.loads(decoded)
                        msg_time = data.get('time')
                        if msg_time is not None and int(msg_time) >= today_zero_ts:
                            msg_id_str = msg_id.decode('utf-8') if isinstance(msg_id, bytes) else msg_id
                            if msg_id_str not in existing_set:
                                existing_set.add(msg_id_str)
                                today_consumed_msgs.append(decoded)
                                today_consumed_codes.append(data.get('code', ''))
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
            today_history_loaded = True
            print(f"[get_stg_log] 历史补读完成，加载 {len(today_consumed_msgs)} 条")

        # block 去掉，改成非阻塞，避免超时导致异常
        msgs = client_r_16380.xreadgroup(
                groupname=group_name,
                consumername=consumer_name,
                streams={stream_key: ">"},
                count=500,
            )
        if msgs:
            for stream, msg_list in msgs:
                for msg_id, msg_data in msg_list:
                    for field_key, field_value in msg_data.items():
                        try:
                            decoded = field_value.decode('utf-8') if isinstance(field_value, bytes) else field_value
                            data = json.loads(decoded)
                            msg_time = data.get('time')
                            if msg_time is not None and int(msg_time) >= today_zero_ts:
                                today_consumed_msgs.append(decoded)
                                today_consumed_codes.append(data.get('code', ''))
                            client_r_16380.xack(stream_key, group_name, msg_id)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            continue

    except Exception as e:
        import traceback
        print(f"[get_stg_log] usr_log 读取失败: {e}")
        traceback.print_exc()

    simple_symbol_dict = {k: v['name'] for k, v in SymbolDict.items()}
    account_dict = {str(v['acc_id']): v['name'] for k, v in NameDict.items()}

    stg_log_list = parseUserMsg(
        today_consumed_msgs,
        simple_symbol_dict,
        account_dict,
        today_consumed_codes
    )

    # mp_inst 部分
    try:
        today_check = now.strftime("%Y%m%d")
        if mp_inst_cached_date != today_check:
            mp_inst_cached_ids  = set()
            mp_inst_cached_date = today_check
            mp_inst_raw_entries = []

        # user_id → 多账户展开映射（资金划转/组合策略用）
        user_accounts_dict = {
            "1002": {
                "acc_ids":    [3, 22, 23, 24, 30],
                "acc_titles": ["苏劲", "付广南", "何晓风", "北京挚盟", "源飞一号"],
            }
        }

        new_mp_inst_list, mp_inst_cached_ids = parseMpInstStream(
            client_r_16380,
            simple_symbol_dict,
            account_dict,
            stream_key="mp_inst",
            cached_ids=mp_inst_cached_ids,
            user_accounts_dict=user_accounts_dict      # ← 新增
        )
        if new_mp_inst_list:
            mp_inst_raw_entries.extend(new_mp_inst_list)

        stg_log_list.extend(mp_inst_raw_entries)
        stg_log_list.sort(key=lambda x: x['time'], reverse=True)

    except Exception as e:
        import traceback
        print(f"[get_stg_log] mp_inst 读取失败: {e}")
        traceback.print_exc()
        # 确保始终有返回值
    return jsonify(stg_log_list)

if __name__ == '__main__':
    init_stream_group()
    app.run(debug=True, port=6001)