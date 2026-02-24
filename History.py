from flask import Flask, render_template, request, jsonify
from pymongo import MongoClient
import configparser
import re
from datetime import datetime
from enum import IntEnum
import pandas as pd
import numpy as np


# 订单状态字典
STATE_DICT = {
    0: "UNKNOWN",
    1: "已报",
    2: "部分成交",
    3: "全部成交",
    4: "部成部撤",
    5: "已撤",
    6: "拒绝",
}


# 策略信号字典
STRATEGY_DICT = {
    'BreakUpHigh1': "前一日烂板新高",
    'BreakUpHigh2': "前两日烂板新高",
    'BreakUpHigh3': "前三日烂板新高",
    'RGR1'        : "两阳夹一阴",
    'RGR2'        : "两阳夹两阴",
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


def time_to_int(time_str):
    if type(time_str) == int:
        return time_str
    # 将字符串时间转换为datetime对象
    time_obj = datetime.strptime(time_str, "%H:%M:%S")
    # 转换为整数格式
    time_int = time_obj.hour * 10000 + time_obj.minute * 100 + time_obj.second
    return time_int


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


def GetSymbolList(Table):
    symboldict = {}
    UplimitTimeList = []

    for data in Table.find():
        # 构造股票列表
        if data['symbol'] in symboldict.keys():
            symboldict[data['symbol']]['CodeName']   = data['name']
            symboldict[data['symbol']]['Max20Close'] = data['max_close_20']
        else:
            symboldict[data['symbol']] = {'CodeName': data['name'], 'Max20Close': data['max_close_20']}

        if 'UplimitTime' in data.keys():
            if data['UplimitTime'] > 3:
                UplimitTimeList.append({'code': data['symbol'], 'codename': data['name'], 'uptimes': data['UplimitTime']})

    return symboldict, UplimitTimeList


def GetNameDict(Table, SymbolDict: dict):
    Acc_Dict = {}
    NameDict = {}
    HoldDict = {}
    if "1600001039" not in NameDict.keys():
        NameDict["1600001039"] = {'acc_id': 96, 'name': 'UST'}
        Acc_Dict[96] = 'UST'
    
    if "10708888" not in NameDict.keys():
        NameDict["10708888"] = {'acc_id': 98, 'name': 'LC'}
        Acc_Dict[98] = 'LC'

    for data in Table.find():
        NameDict[data['acc_no']] = {'acc_id': data['acc_id'], 'name': data['name']}
        Acc_Dict[data['acc_id']] = data['name']

        for items in data['hold_list']:
            if items[0] in SymbolDict.keys():
                CodeName = SymbolDict[items[0]]['CodeName']
            else:
                CodeName = items[0]

            Key = str(data['acc_id']) + "_" + items[0]
            HoldDict[Key] = {'用户名称': data['name'], '股票代码': items[0], '股票名称': CodeName, '持仓数量': items[1]}

    # HoldDict key值为 acc_id + _ + code
    return Acc_Dict, NameDict, HoldDict


def GetPastHold(Table, SellTable, Past_Hold: dict, NameDict: dict, SymbolDict):
    for data in Table.find():
        for Code, Vol in data["HoldDict"].items():
            Key = str(data["acc_id"]) + "_" + Code
            if Code in SymbolDict.keys():
                CodeName = SymbolDict[Code]['CodeName']
            else:
                CodeName = Code
            if Key not in Past_Hold.keys():
                Past_Hold[Key] = {'用户名称': data['Name'], '股票代码': Code, '股票名称': CodeName, '持仓数量': Vol}

    for data in SellTable.find():
        AccNo = data['account_no'] if len(data['account_no']) < 12 else data['account_no'][:-2]
        if AccNo not in NameDict.keys():
            continue
        Key = str(NameDict[AccNo]['acc_id']) + "_" + data['code']

        if Key not in Past_Hold.keys():
            continue
        if '开始时间' not in Past_Hold[Key].keys():
            Past_Hold[Key]['开始时间'] = data['order_time']
            Past_Hold[Key]['结束时间'] = data['order_time']
            Past_Hold[Key]['成交数量'] = data['vol']
        else:
            Past_Hold[Key]['结束时间'] = data['order_time']
            Past_Hold[Key]['成交数量'] += data['vol']
    
    HoldList = []
    for key, value in Past_Hold.items():
        if '开始时间' not in value.keys():
            value['开始时间'] = 0
            value['结束时间'] = 0
            value['成交数量'] = 0

        HoldList.append(value)

    return HoldList


def GetPastHoldDirect(Table, SymbolDict: dict):
    HoldList = []
    for data in Table.find():
        CodeName = SymbolDict[data['code']]['CodeName'] if data['code'] in SymbolDict.keys() else data["code"]
        HoldList.append({"用户名称": data["user"], "股票代码": data["code"], "股票名称": CodeName, "持仓数量": data["vol"],
                         "开始时间": data["StartTime"], "结束时间": data["EndTime"], "成交数量": data["TradeVol"]})
        
    return HoldList


def GetHold(Table, AccDict: dict, NameDict: dict, SymbolDict: dict):
    HoldList = []
    for data in Table.find():
        # 原版持仓数据
        if "account_no" in data.keys():
            Vol = data['cur_vol'] - data['sellable_vol'] - data['frozen_vol']
            if Vol > 0:
                acc_no = data['account_no'][:-2] if len(data['account_no']) >= 14 else data['account_no']
                # 匹配用户名称
                Name = NameDict[acc_no]['name'] if acc_no in NameDict.keys() else acc_no
                # 匹配代码名称
                CodeName = SymbolDict[data['code']]['CodeName']  if data['code'] in SymbolDict.keys() else data['code']

                # 构造持仓list
                HoldList.append({'用户名称': Name, '股票代码':data['code'], '股票名称': CodeName, '持仓数量': Vol})
                HoldList = sorted(HoldList, key=lambda x: x['用户名称'], reverse=True)
        
        # 新版持仓数据
        else:
            # 匹配用户名称
            Name = AccDict[data['acc_id']] if data["acc_id"] in AccDict.keys() else data["acc_id"]
            # 匹配代码名称
            CodeName = SymbolDict[data['code']]['CodeName']  if data['code'] in SymbolDict.keys() else data['code']

            # 构造持仓list
            HoldList.append({'用户名称': Name, '股票代码':data['code'], '股票名称': CodeName, '持仓数量': data["vol"]})

    return HoldList


def Get_UsrBuyStrCode(Table, SymbolDict):
    data_list = []
    for data in Table.find():
        Usr    = data['name']
        Time   = data['time'].split(' ')[1]
        Symbol = data['code']
        if Symbol in SymbolDict.keys():
            SymbolName = SymbolDict[Symbol]['CodeName']
        else:
            SymbolName = Symbol
        if 'msg' in data.keys():
            Msg = data['msg']
        else:
            Msg = ""
        data_list.append({"用户名称": Usr, "策略时间": Time, "股票代码": Symbol, "股票名称": SymbolName, "策略信息": Msg})

    data_list = sorted(data_list, key=lambda x: x['策略时间'])
    
    return data_list


def GetMonitorList(Table, SymbolDict: dict):
    data_list = []

    for data in Table.find():
        Code = data['code']
        if Code in SymbolDict.keys():
            CodeName = SymbolDict[Code]['CodeName']
        else:
            CodeName = Code
        OccurTime = data['Time'].strftime("%H:%M:%S")
        Type = STRATEGY_DICT[data["type"]]
        data_list.append({"更新时间": OccurTime, "股票代码": Code, "股票名称": CodeName, "策略信息": Type})

    data_list = sorted(data_list, key=lambda x: x['更新时间'], reverse=False)

    return data_list


def Get_UsrSellOrd(Table, NameDict: dict, SymbolDict: dict):
    SellOrdDict = {}
    for data in Table.find():
        if len(data['account_no']) >= 14:
            acc_no = data['account_no'][:-2]
        else:
            acc_no = data['account_no']
        if acc_no in NameDict.keys():
            acc_id = NameDict[acc_no]['acc_id']
            Usr    = NameDict[acc_no]['name']
        else:
            acc_id = acc_no
            Usr    = acc_no
        # 剔除拒绝单
        if data['state'] == 6:
            continue
        
        Symbol = data['code']
        if Symbol in SymbolDict.keys():
            SymbolName = SymbolDict[Symbol]['CodeName']
        else:
            SymbolName = Symbol
        # 构造key(每个用户的acc_id + code, 成交vol计算和)
        _id = str(acc_id) + '_' + data['code']
        
        if _id not in SellOrdDict.keys():
            SellOrdDict[_id] = {"user": Usr, "time": data['order_time'], "symbol": Symbol, "codename": SymbolName, 
                                "local_id": [data['local_id']], "vol": data['vol']}
        elif data['local_id'] not in SellOrdDict[_id]["local_id"]:
            SellOrdDict[_id]["local_id"].append(data['local_id'])
            # 更新成交时间/数量
            SellOrdDict[_id]["time"] = data['order_time']
            SellOrdDict[_id]["vol"] += data['vol']

    return list(SellOrdDict.values())


def GetUpper20Close(Table, SymbolDict):
    data_list = []
    for doc in Table.find():
        if doc['code'] in SymbolDict.keys():
            CodeName = SymbolDict[doc['code']]['CodeName']
        else:
            CodeName = doc['code']
        
        data_list.append({"股票代码": doc['code'], "股票名称": CodeName, '20收高': doc['max_close_20'], '当前价格': doc['last_pr']})

    return data_list


def is_decrease(lst: list):
    # 判断是否大于3次刷新并满足递减条件
    if len(lst) < 3:
        return False
    Is_dec = all(x > y for x, y in zip(lst, lst[1:]))
    return Is_dec


def GetJHBuy2(db, SymbolDict):
    Table = db['JHBuy2List']
    data_list = []
    # 如果表格存在
    if Table.estimated_document_count() > 0:
        for doc in Table.find():
            data_list.append({'code': doc['code'], 'codename': doc['codename'], 'time': doc['time'], 
                              'buy2vol': doc['buy2vol'], 'buy2amt': doc['buy2amt'], 'Is_Rise': doc['Is_Rise']})
    else:
        Table = db['CallauctionUplimitStock']
        for data in Table.find():
            if is_decrease(data['b1vol_arr']):
                if data['code'] in SymbolDict.keys():
                    Name = SymbolDict[data['code']]['name']
                else:
                    Name = data['code']
                data_list.append({'code': data['code'], 'codename': Name, 'time': int(data['data_time'].strftime("%H%M%S")),
                        'buy2vol': data['b1vol_arr'][-10:], 'buy2amt': round(data['b1amt'] / 10000, 4), 'Is_Rise': True})

    return data_list


def SortByTime(item):
    key = list(item.keys())[0]
    return int(key.split('-')[1])


def GetRank(Table):
    UsrOrdList = []
    for doc in Table.find({"side": 1}):
        UsrOrdList.append(doc)

    UST_ACC    = '1600001039'
    REM_ACC    = '02709900326501'
    LC_ACC     = '10708888'
    REM2_ACC   = '02709900344201'
    test_symbol = ['000001', '600000']

    RankList    = []
    UST_OrdDict = {}
    REM_OrdDict = {}
    LC_OrdDict  = {}
    REM_A5Dict  = {}

    # 遍历用户已报单list
    for item in UsrOrdList:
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
        elif item['account_no'] == REM_ACC:
            if key not in REM_OrdDict.keys():
                REM_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < REM_OrdDict[key][1] or REM_OrdDict[key][1] == 0):
                REM_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == LC_ACC:
            if key not in LC_OrdDict.keys():
                LC_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < LC_OrdDict[key][1] or LC_OrdDict[key][1] == 0):
                LC_OrdDict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
        elif item['account_no'] == REM2_ACC:
            if key not in REM_A5Dict.keys():
                REM_A5Dict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]
            # 如果当前seq不为0,且当前seq小于已存seq(同一轮次), 或者已存seq为0(同一轮次存在未报出的订单)
            # 若重启,已存seq为最小seq,逻辑相同
            elif item['seq'] != 0 and (item['seq'] < REM_A5Dict[key][1] or REM_A5Dict[key][1] == 0):
                REM_A5Dict[key] = [item['order_time'].strftime("%H%M%S"), item['seq']]

    _ust   = set(UST_OrdDict.keys())
    _rem   = set(REM_OrdDict.keys())
    _lc    = set(LC_OrdDict.keys())
    _remA5 = set(REM_A5Dict.keys())
    # 合并key
    all_keys = list(_ust | _rem | _lc | _remA5)

    for item in all_keys:
        if item in UST_OrdDict.keys():
            _key = item[0:6] + '-' + UST_OrdDict[item][0]
            UST_Seq = UST_OrdDict[item][1]

            if item in REM_OrdDict.keys():
                REM_Seq = REM_OrdDict[item][1]
            else:
                REM_Seq = 0

            if item in LC_OrdDict.keys():
                LC_Seq = LC_OrdDict[item][1]
            else:
                LC_Seq = 0

            if item in REM_A5Dict.keys():
                REMA5_Seq = REM_A5Dict[item][1]
            else:
                REMA5_Seq = 0
        elif item in REM_OrdDict.keys():
            _key = item[0:6] + '-' + REM_OrdDict[item][0]
            UST_Seq = 0
            REM_Seq = REM_OrdDict[item][1]

            if item in LC_OrdDict.keys():
                LC_Seq = LC_OrdDict[item][1]
            else:
                LC_Seq = 0

            if item in REM_A5Dict.keys():
                REMA5_Seq = REM_A5Dict[item][1]
            else:
                REMA5_Seq = 0
        elif item in LC_OrdDict.keys():
            _key = item[0:6] + '-' + LC_OrdDict[item][0]
            UST_Seq = 0
            REM_Seq = 0
            LC_Seq = LC_OrdDict[item][1]

            if item in REM_A5Dict.keys():
                REMA5_Seq = REM_A5Dict[item][1]
            else:
                REMA5_Seq = 0
        else:
            UST_Seq = 0
            REM_Seq = 0
            LC_Seq  = 0
            REMA5_Seq = 0

        # 如果仅一家报单
        count_zeros = (UST_Seq == 0) + (REM_Seq == 0) + (LC_Seq == 0) + (REMA5_Seq == 0)
        if count_zeros >= 3:
            continue

        # 构造value
        _value = {'ust': UST_Seq, 'rem': REM_Seq, "lc": LC_Seq, 'rem2': REMA5_Seq}
        RankList.append({_key : _value})

    RankList.sort(key=SortByTime)

    return RankList


def GetOrdDict(Table, NameDict: dict, SymbolDict: dict):
    ord_dict_2 = {}
    ord_dict_3 = {}
    data_dict  = {}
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
        Name = SymbolDict[data['code']]['CodeName'] if data['code'] in SymbolDict.keys() else data['code']
        # 获取对应市场
        market = 1 if data['code'][0] == '6' else 2
            
        # 构造key值
        Key = str(acc_id) + '_' + str(market) + '_' + str(data['local_id'])
        # 区分2/3期订单
        if data['exec_id'] == -1:
            # 构造2期订单mongo信息字典(用于展示订单数据)
            IdentId = str(acc_id) + '_' + str(market) + '_' + str(data['exec_id'])
            ClxId   = 'NULL'
            ord_dict_2[Key] = {'code': data['code'], 'CodeName': Name, 'usr': Usr, 'local_id': data['local_id'], 'vol': data['vol'],
                               'clx_ident': ClxId, 'Ident_id': IdentId, 'state': STATE_DICT[data['state']],
                            }
        else:
            # 构造3期订单mongo信息字典(用于展示订单数据),IsMatch用于标记是否已匹配(避免多次重复匹配)
            IdentId = str(acc_id) + '_' + str(market) + '_' + str(data['exec_id'])
            ClxId   = str(acc_id) + '_' + str(market) + '_' + str(data['clx_exec_id'])
            ord_dict_3[Key] = {'code': data['code'], 'CodeName': Name, 'usr': Usr, 'local_id': data['local_id'], 'vol': data['vol'],
                               'clx_ident': ClxId, 'Ident_id': IdentId, 'state': STATE_DICT[data['state']],
                            }

        # 构造报单字典(用于展示全息图例)
        _Key = data['code'] + '-' + str(time_to_int(data['order_time'])).zfill(6)
        if _Key not in data_dict.keys():
            # vol 转换为手
            data_dict[_Key] = {Usr: {'msg': '', 'VolList': [int(data['vol'] / 100)], '_id': Key}}
        else:
            if Usr not in data_dict[_Key].keys():
                data_dict[_Key][Usr] = {'msg': '','VolList': [int(data['vol'] / 100)], '_id': Key}
            else:
                data_dict[_Key][Usr]['VolList'].append(int(data['vol'] / 100))

    for key, value in data_dict.items():
        for _key, _value in value.items():
            if _key == 'VolList':
                _value = list(set(_value))
                data_dict[key][_key]['VolList'] = _value

    return ord_dict_2, ord_dict_3, data_dict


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


def Get_UpGrade_Msg_2(Table, OrdDict: dict):
    OrdMsg = {}
    for data in Table.find():
        market = 1 if data['code'][0] == '6' else 2
        key = str(data['account_id']) + '_' + str(market) + '_' + str(data['exec_id'])

        # 策略大类-买入
        if data['stg_cat'] == 1:
            if key in OrdDict.keys():
                OrdMsg[key] = OrdDict[key]
                ApiNs = Get_Nano(data['msg']['atime']) if 'atime' in data['msg'].keys() else 0
                OrdMsg[key]['stg_name'] = data['stg_name']
                OrdMsg[key]['quote_ns'] = data['msg']['ltime']
                OrdMsg[key]['send_msg'] = "{},seq={},b1vol={}>{}".format(format_nanoseconds(data['msg']['ltime']), data['msg']['seq'], 
                                                                                    data['msg']['b1vol'], data['msg']['min_vol'])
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

    return OrdMsg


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


def Get_UpGrade_Msg_3(Table, OrdDict: dict):
    # 需要构造的msg
    OrdMsg = {}
    # 获取报单信息msg
    RedisMsg_Dict = {}
    # 输出解析后的数据查看结果
    for data in Table.find():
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
            OrdMsg[key]['ApiNs']    = RedisMsg_Dict[value['Ident_id']]['ApiNs']
            OrdMsg[key]['quote_ns'] = RedisMsg_Dict[value['Ident_id']]['quote_ns']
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

    return OrdMsg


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


def GetSnapShot(OrdDict: dict, Table):
    SnapshotDict = {}
    CodeTimeDict = {}
    SnapShotList = []
    for data in Table.find():
        key = data['code'] + '-' + str(data['uplimit_time']).zfill(6)
        SnapshotDict[key] = data['vol_list']
        if data['code'] in CodeTimeDict.keys():
            CodeTimeDict[data['code']].append(data['uplimit_time'])
        else:
            CodeTimeDict[data['code']] = [data['uplimit_time']]

    for key, value in OrdDict.items():
        if key in SnapshotDict.keys():
            OrdDict[key]['VolList'] = SnapshotDict[key]
        else:
            code = key.split('-')[0]
            # 找到小于当前时间的最近一次涨停切片
            if code not in CodeTimeDict.keys():
                continue
            MatchTime = FindLastUplimit(CodeTimeDict[code], int(key.split('-')[1]))
            MatchKey = code + '-' + str(MatchTime).zfill(6)
            OrdDict[key]['VolList'] = SnapshotDict[MatchKey]

        SnapShotList.append({key: OrdDict[key]})

    return SnapShotList


def TransFormShowData(DataList: list):
    if len(DataList) == 0:
        return DataList
    df = pd.DataFrame(DataList)

    # 新增行情到柜台列
    df['行情到柜台'] = np.where(df['quotens'] != 0, df['recvns'] - df['quotens'], 0)
    # 新增穿柜台时间列
    df['穿柜台时间'] = df['sendns'] - df['recvns']
    # 新增回报时间列-转化为ms时间
    df['回报时间'] = ((df['acptns'] - df['sendns']) / 1000000).round(3)

    # 新增Time, QuoteNs, RecvNs, SendNs, AcptNs列
    df['QuoteNs'] = np.where(df['quotens'] == 0, 0, df['quotens'].apply(Get_Nano))
    df['Time'] = np.where(df['quotens'] == 0, df['recvns'].apply(NanoToHHMMSS), df['quotens'].apply(NanoToHHMMSS))
    df['RecvNs'] = df['recvns'].apply(Get_Nano)
    df['SendNs'] = df['sendns'].apply(Get_Nano)
    df['AcptNs'] = df['acptns'].apply(Get_Nano)

    df = df[['usr', 'code', 'CodeName', 'local_id', 'Vol', 'Time', 'QuoteNs', 'RecvNs', 'SendNs', 'AcptNs', '行情到柜台', '穿柜台时间', '回报时间']]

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


def GetGTData(OrdMsg_2: dict, OrdMsg_3: dict, NameDict: dict, SymbolDict: dict, Table):
    if Table.estimated_document_count() <= 0:
        return []
    MergDict = OrdMsg_2.copy()
    MergDict.update(OrdMsg_3)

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
        CodeName = SymbolDict[data['code']]['CodeName'] if data['code'] in SymbolDict.keys() else data['code']
        QuoteNs  = MergDict[Key]['quote_ns'] if Key in MergDict.keys() else 0
        OrdList.append(
            {
             'usr': Name, 'code': data['code'], 'CodeName': CodeName, 'local_id': data['local_id'], 'Vol': data['Vol'],
             'quotens': QuoteNs, 'recvns': data['recvns'], 'sendns': data['sendns'], 'acptns': data['acptns']    
            }
        )

    dfGTData = TransFormShowData(OrdList)
    # 这里返回的是一个list
    return dfGTData.to_dict('records')  


def GetOrdMsg(DB, NameDict: dict, SymbolDict: dict):
    Table = DB['totalSendOrd']

    # 获取2/3期订单dict
    OrdDict2, OrdDict3, OrdDict = GetOrdDict(Table, NameDict, SymbolDict)

    OrdMsgTable_2   = DB['OrdMsg_2']
    UpGradeOrdDict2 = Get_UpGrade_Msg_2(OrdMsgTable_2, OrdDict2)

    OrdMsgTable_3   = DB['OrdMsg_3']
    UpGradeOrdDict3 = Get_UpGrade_Msg_3(OrdMsgTable_3, OrdDict3)

    OrdMsg = list(UpGradeOrdDict2.values()) + list(UpGradeOrdDict3.values())

    # 查找msg,重构OrdDict
    OrdDict = GetOrdMsgDict(OrdDict, UpGradeOrdDict2, UpGradeOrdDict3)

    # 构造涨停切片Dict
    Table_Snapshot = DB['uplimit_snapshot']
    SnapShot = GetSnapShot(OrdDict, Table_Snapshot)

    # 获取当天柜台数据
    Table_EAG = DB['EagData']
    GTData = GetGTData(UpGradeOrdDict2, UpGradeOrdDict3, NameDict, SymbolDict, Table_EAG)

    return OrdMsg, SnapShot, GTData


app = Flask(__name__)

# 配置MongoDB连接
_config = './config.ini'
sec_17 = 'mongo-17'
ClientLocal = MongoLogin(_config, sec_17)

def is_valid_date(date_str):
    """检查日期格式是否为YYYYMMDD"""
    if not re.match(r'^\d{8}$', date_str):
        return False
    try:
        datetime.strptime(date_str, '%Y%m%d')
        return True
    except ValueError:
        return False

@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        date_input = request.form.get('date')

        if not isinstance(date_input, str):
            date_input = str(date_input)  # 转换为字符串

        if not is_valid_date(date_input):
            return jsonify({
                'status': 'error',
                'message': '日期格式不正确,请使用YYYYMMDD格式'
            })
        
        # 数据库名格式为 yyyy_mm_dd
        inputDB = f"{date_input[:4]}{date_input[4:6]}{date_input[6:]}"
        
        # 检查数据库是否存在
        if inputDB not in ClientLocal.list_database_names():
            return jsonify({
                'status': 'error',
                'message': f'日期 {date_input} 对应的数据库不存在'
            })
        
        '''
            表格展示项示例格式
        '''
        
        # SymbolDict = {'000001': {'CodeName': '平安银行', 'Max20Close': 12.21}, }
        # NameDict = {'1600001039': {'acc_id': 96, 'name': 'UST'},  }
        # AccDict = {96: 'UST', }
        # Past_Hold = [{'用户名称': 'test', '股票代码': '000001', '股票名称': '平安银行', '持仓数量': 1000} ]
        # Hold = [{'用户名称': 'test', '股票代码': '000001', '股票名称': '平安银行', '持仓数量': 3000} ] 
        # UsrStr = [{'用户名称': 'test', '策略时间': '09:50:21', '股票代码': '000001', '股票名称': '平安银行'} ]
        # MonitorList = [{"code": Code, "codename": CodeName, "time": OccurTime, "type": Type} ]
        # Upper20Close = [{'股票代码': '000001', '股票名称': '平安银行', '20收高': 12.21, '当前价格': 13.15} ]
        # JHBuy2 = [
        #     {'code': '000001', 'codename': '平安银行', 'time': '092136','buy2vol': [1,2,3,4,5], 'buy2amt': 1234.5678, 'Is_Rise': True},
        #     {'code': '000002', 'codename': '万科A', 'time': '092316','buy2vol': [3,4,5,6,7], 'buy2amt': 5678.1234, 'Is_Rise': False},
        # ]
        # UplimitTime = [
        #     {'code': '000001', 'codename': '平安银行', 'uptimes': 5},
        #     {'code': '000002', 'codename': '万科A', 'uptimes': 11}, ...
        # ]
        # Rank = [
        #     {"002436-093541": {'ust':3356256, 'rem': 3356248, 'lc':3356259, 'rem2': 3356261}},
        #     {"002622-102135": {'ust':8356211, 'rem': 8356261, 'lc':8356235, 'rem2': 8356218}},
        # ]
        # UplimitSnapShot = [
        #     {"001257-093230": {'VolList': [1, 2, 3, 4, 5, 6, 7],         "user1": [{'msg': 'test_11'}, [1, 2]], "user2": [{'msg': 'test_21'}, [3, 6]]}},
        #     {"600125-102418": {'VolList': [11, 12, 13, 14, 15, 16, 17],  "user1": [{'msg': 'test_12'}, [11, 12]], "user2": [{'msg': 'test_22'}, [15, 17]]}},
        #     {"300324-132856": {'VolList': [21, 22, 23, 24, 25, 26, 27],  "user1": [{'msg': 'test_13'}, [24, 27]], "user2": [{'msg': 'test_23'}, [21, 25]]}},
        # ]

        # OrdMsg = [
        #     {'code': '000001', 'CodeName': '平安银行', 'local_id': 100001, 'vol': 5000, 'state': '已报', 'stg_name': 'B1Vol', 
        #      'clx_stg': 'B1AMT', 'usr': 'test', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
        #     {'code': '000002', 'CodeName': '万科A', 'local_id': 100002, 'vol': 8000, 'state': '已报', 'stg_name': 'B1Vol', 
        #      'clx_stg': 'B1AMT', 'usr': 'test_1', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
        #     {'code': '600351', 'CodeName': '亚宝药业', 'local_id': 100003, 'vol': 12000, 'state': '已报', 'stg_name': 'B1Vol', 
        #      'clx_stg': 'B1AMT', 'usr': 'test', 'send_msg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'clx_msg': 'Clx_Test_3'},
        # ]
        
        # GTDataList = [
        #     {'usr': '昊阳3号_苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
        #     'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 635, '回报时间': 2.256},
        # ]

        '''
            以下是获取各表格数据
        ''' 
        # 获取SymbolDict
        SymbolDict, UplimitTime = GetSymbolList(ClientLocal[inputDB]['StockFactor'])
        # 获取用户列表
        AccDict, NameDict, Past_Hold = GetNameDict(ClientLocal[inputDB]['CustomList'], SymbolDict)
        # 获取昨仓
        if "PastHold" in ClientLocal[inputDB].list_collection_names() and ClientLocal[inputDB]["PastHold"].count_documents({"code": {"$exists": True}}):
            Past_Hold = GetPastHoldDirect(ClientLocal[inputDB]["PastHold"], SymbolDict)
        else:
            Past_Hold = GetPastHold(ClientLocal[inputDB]['PastHold'], ClientLocal[inputDB]['totalSellOrd'], Past_Hold, NameDict, SymbolDict)
        # 获取今仓
        Hold = GetHold(ClientLocal[inputDB]['totalposition'], AccDict, NameDict, SymbolDict)
        # 获取策略统计
        UsrStr = Get_UsrBuyStrCode(ClientLocal[inputDB]['Usr_Str_Code'], SymbolDict)
        # 获取策略信号
        MonitorList = GetMonitorList(ClientLocal[inputDB]['MonitorCode'], SymbolDict)
        # 获取20日收高
        Upper20Close = GetUpper20Close(ClientLocal[inputDB]['Upper20Close'], SymbolDict)
        # 获取集合买二
        JHBuy2 = GetJHBuy2(ClientLocal[inputDB], SymbolDict)
        # 获取Rank数据
        Rank = GetRank(ClientLocal[inputDB]['userorder'])
        # 获取订单明细和涨停切片数据
        OrdMsg, UplimitSnapShot, GTDataList = GetOrdMsg(ClientLocal[inputDB], NameDict, SymbolDict)

        # 打包数据
        tables = [
            {"name": "昨持仓", "data": Past_Hold, "count": len(Past_Hold)},
            {"name": "今持仓", "data": Hold, "count": len(Hold)},
            {"name": "策略统计", "data": UsrStr, "count": len(UsrStr)},
            {"name": "策略信号", "data": MonitorList, "count": len(MonitorList)},
            {"name": "Rank", "data": Rank, "count": len(Rank)},
            {"name": "涨停切片", "data": UplimitSnapShot, "count": len(UplimitSnapShot)},
            {"name": "20日收高", "data": Upper20Close, "count": len(Upper20Close)},
            {"name": "集合买二", "data": JHBuy2, "count": len(JHBuy2)},
            {"name": "涨停次数", "data": UplimitTime, "count": len(UplimitTime)},
            {"name": "报单明细", "data": OrdMsg, "count": len(OrdMsg)},
            {"name": "柜台数据明细", "data": GTDataList, "count": len(GTDataList)},
        ]

        return jsonify({
            'status': 'success',
            'date': date_input,
            'db_name': inputDB,
            'tables': tables
        })
    
    return render_template('index_history.html')


if __name__ == '__main__':
    app.run(debug=True, port=5007)


# Past_Hold = {'用户名称': 'test', '股票代码': '000001', '股票名称': '平安银行', '持仓数量': 1000}
# Hold = {'用户名称': 'test', '股票代码': '000001', '股票名称': '平安银行', '持仓数量': 3000}
# UsrStr = {'用户名称': 'test', '策略时间': '09:50:21', '股票代码': '000001', '股票名称': '平安银行'}
# Upper20Close = {'股票代码': '000001', '股票名称': '平安银行', '20收高': 12.21, '当前价格': 13.15}
# Rank = [
#     {"002436-093541": {"ust":3356256, 'rem': 3356248, "lc":3356259, 'rem2': 3356261}},
#     {"002622-102135": {"ust":8356211, 'rem': 8356261, "lc":8356235, 'rem2': 8356218}},
# ]
# UplimitSnapShot = {
#     "key1": [[1, 2, 3, 4, 5, 6, 7], {"user1": [{'time': 93121152, 'vol': 5000}, [1, 2]], "user2": [{'time': 93121151, 'vol': 3000}, [3, 6]]}]
# }
# JHBuy2 = [
#     {'code': '000001', 'codename': '平安银行', 'time': '092136','buy2vol': [1,2,3,4,5], 'buy2amt': 1234.5678, 'Is_Rise': True},
#     {'code': '000002', 'codename': '万科A', 'time': '092316','buy2vol': [3,4,5,6,7], 'buy2amt': 5678.1234, 'Is_Rise': False},
# ]
# UplimitTime = [
#     {'code': '000001', 'codename': '平安银行', 'uptimes': 5},
#     {'code': '000002', 'codename': '万科A', 'uptimes': 11},
# ]
# OrdMsg = [
#     {'code': '000001', 'codename': '平安银行', 'local_id': 100001, 'Vol': 5000, 'State': '已报', 'BuyStr': 'B1Vol', 
#     'ClxStr': 'B1AMT', 'usr': 'test', 'BuyMsg': 'Buy_Test_1', 'ApiNs': 123456789, 'Session':5, 'ClxMsg': 'Clx_Test_3'},
# ]