from pymongo import MongoClient as mc
from datetime import datetime
import configparser
import pandas as pd
import numpy as np
import os
from flask import Flask, render_template, jsonify

app = Flask(__name__)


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


def is_decrease(lst):
    if len(lst) < 3:
        return False
    Is_dec = all(x >= y for x, y in zip(lst, lst[1:]))
    return Is_dec


def GetJHBuy2(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    now = datetime.now()
    _Cache = datetime(now.year, now.month, now.day,  9, 18, 29)

    VolUpDict = {}
    # 当满足条件的list超长时,取最新的十次(90s)
    for data in table.find():
        if data['data_time'] >= _Cache:
            print(data['code'], data['data_time'], _Cache)
        if is_decrease(data['b1vol_arr']):
            VolUpDict[data['code']] = [data['code'], round(data['b1amt'], 2), data['b1vol_arr'][-10:]]

    return VolUpDict


def GetUplimitSnapShot(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    dict_data = {}
    for data in table.find():
        key = data['code'] + str(data['uplimit_time']).zfill(6)
        dict_data[key] = data['vol_list']

    return dict_data


def GetSendOrd(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename) 

    UsrOrdList = []
    for data in table.find({"side": 1}):
        UsrOrdList.append(data)

    return UsrOrdList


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

    print(len(UST_OrdDict), len(REM_OrdDict), len(LC_OrdDict))

    for key, value in REM_OrdDict.items():
        print(key, value)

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

    # for item in Rank_List:
    #     print(item)


def Get_Nano(nanoseconds):
    ns = nanoseconds % 1000000000
    return ns


def NanoToHHMMSS(nanoseconds):
    seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(seconds)
    formatted_time = dt.strftime('%H%M%S')
    return int(formatted_time)


def GetGTData(file: str):
    if not os.path.exists(file):
        print("{} not exist".format(file))
        return
    df = pd.read_csv(file, encoding='gbk')

    df['code'] = df['code'].apply(lambda x: str(x).zfill(6))
    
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

    df = df[['usr', 'code', 'CodeName', 'local_id', 'Time', 'QuoteNs', 'RecvNs', 'SendNs', 'AcptNs', '行情到柜台', '穿柜台时间', '回报时间']]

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
    
    return df, result


@app.route('/')
def main():
    _file = './GTDataSample.csv'
    df_GTData, df_stats = GetGTData(_file)

    print(df_GTData)

    # json_data = jsonify(df_GTData.to_dict('records'))
    
    return render_template('index_unit.html', data=df_GTData.to_dict('records'), stats=df_stats.to_dict('records'))


if __name__ == '__main__':
    app.run(debug=True)






# # 登陆120mongo
# _config = './config.ini'
# sec_120 = 'mongo-120'
# client_120 = MongoLogin(_config, sec_120)

# sec_47 = 'mongo_local'
# client_47  = MongoLogin(_config, sec_47)

# 获取集合买二数据
# basename  = 'Stock_Info'
# tablename = 'CallauctionUplimitStock'
# VolUpDict = GetJHBuy2(client_47, basename, tablename)

# 获取各股涨停瞬间数据
# basename  = 'UST_Cloud'
# tablename = 'uplimit_snapshot'
# SnapShotDict = GetUplimitSnapShot(client_47, basename, tablename)

# 获取用户报单数据
# basename  = 'UST_Cloud'
# tablename = 'userorder' 
# OrdList = GetSendOrd(client_47, basename, tablename)

# Rank = GetRank(OrdList)
