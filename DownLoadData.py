# 该脚本用于盘后将当日数据留存数据库
# from pymongo import MongoClient as mc
from pymongo import MongoClient
from datetime import datetime
import configparser
import redis
import json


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
    client_120  120数据库
'''
def DownLoadMongoData(client_17, client_47, client_120, Today):
    '''
    获取需要复制的表
    '''
    CustomListTB = client_120['REM_Cloud']['CustomList']                  # 用户列表
    PastHoldTB   = client_120['REM_Cloud']['PastHold']                    # 昨仓表
    HoldTB       = client_120['REM_Cloud']['totalposition']               # 今仓表
    UsrStr       = client_120['REM_Cloud']['Usr_Str_Code']                # 用户策略统计表
    TotalOrd     = client_120['REM_Cloud']['totalSendOrd']                # 用户报单统计表
    TotalSell    = client_120['REM_Cloud']['totalSellOrd']                # 用户卖单统计表
    TickLevel    = client_120['REM_Cloud']['ticklevel']
    EagData      = client_120['REM_Record'][Today]
    
    SymbolList   = client_47['Stock_Info']['StockFactor']                 # 股票列表+20日收
    JHBuy2       = client_47['Stock_Info']['CallauctionUplimitStock']     # 集合买二表
    JHBuy2List   = client_47['Stock_Info']['JHBuy2List']
    UserOrd2     = client_47['UST_Cloud']['userorder']                    # 2期用户报单表(Rank)
    SnapShot     = client_47['UST_Cloud']['uplimit_snapshot']             # 涨停切片
    MonitorCode  = client_47['Front_Info']['MonitorCode']                 # 策略信号

    '''
    源列表和目标列表对应字典
    '''
    # 源表和目标表对应dict
    SourceTBDict = {'CustomList':                   CustomListTB,
                    'PastHold':                     PastHoldTB,
                    'totalposition':                HoldTB,
                    'Usr_Str_Code':                 UsrStr,
                    'totalSendOrd':                 TotalOrd,
                    'totalSellOrd':                 TotalSell,
                    'StockFactor':                  SymbolList,
                    'CallauctionUplimitStock':      JHBuy2, 
                    'JHBuy2List':                   JHBuy2List,
                    'userorder':                    UserOrd2,
                    'uplimit_snapshot':             SnapShot,
                    'EagData':                      EagData,
                    'MonitorCode':                  MonitorCode,
                    }
    
    # 错误信息
    err_msg = ''

    # 指定dbname
    Today = datetime.now().strftime("%Y%m%d")
    db = client_17[Today]
    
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


def InsertOrdMsg(Table, client):
    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    # 错误信息
    err_msg = ''
    
    # 获取msg
    list_data = client.lrange('StgLog', 0, -1)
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
def DownLoadRedisData(client_17, client_120, client_47):
    # 指定table
    Today = datetime.now().strftime("%Y%m%d")
    Table_2 = client_17[Today]['OrdMsg_2']
    Table_3 = client_17[Today]['OrdMsg_3']

    err_msg = ''
    err_msg += InsertOrdMsg(Table_2, client_47)
    err_msg += InsertOrdMsg(Table_3, client_120)

    return err_msg


def main():
    # 登陆120mongo
    _config = './config.ini'
    sec_120 = 'mongo-120'
    mongo120 = MongoLogin(_config, sec_120)

    # 登陆47mongo
    sec_47 = 'mongo-47'
    mongo47 = MongoLogin(_config, sec_47)

    # 登陆本地mongo
    sec_17 = 'mongo-17'
    mongo17 = MongoLogin(_config, sec_17)

    # 登陆120redis/47redis
    redis_sec_120 = 'redis-120'
    redis120 = RedisLogin(_config, redis_sec_120)

    redis_sec_47 = 'redis-47'
    redis47 = RedisLogin(_config, redis_sec_47)

    Today = datetime.now().strftime("%Y%m%d")
    db = mongo17[Today]

    err_mongod = DownLoadMongoData(mongo17, mongo47, mongo120, Today)
    err_redis  = DownLoadRedisData(mongo17, redis120, redis47)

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
        msg = "今日 {} 历史数据 {} 下载完毕, 共下载 {} 个集合, 总大小为 {}".format(Today, db, size_info['collections'], size_info['total_size'])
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
    To_Redis(redis47, ListName, msg, err_list)


if __name__ == '__main__':
    main()