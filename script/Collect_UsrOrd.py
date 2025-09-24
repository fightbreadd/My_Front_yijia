# 用于采集120/8/bj服务器客户策略启动情况
from pymongo import MongoClient as mc
from datetime import datetime
import configparser
import redis
import time
import json

scan_num = 100

NameDict = {
    # 1:    "__",
    # 2:    "李丽娜",
    # 3:    "苏劲",
    # 4:    "杨黎",
    # 5:    "胡文忠",
    # 6:    "贺俊",
    # 8:    "孟璐",
    # 7:    "王媛媛",
    # 9:    "杨涛",
    # 10:   "魏力",
    # 11:   "张春",
    # 12:   "魏莱",
    # 13:   "黄云松",
    # 14:   "昊阳2号",
    # 15:   "昊阳1号",
    # 16:   "杨寿聪",
    # 17:   "昊阳3号_苏州",
    # 18:   "昊阳3号_上海",
    # 19:   "昊阳6号",
    # 20:   "华彩1号",
    # 96:   "UST"
    # 98:   "LC"
}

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
    client  = mc(uri)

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


def GetNameDict(client):
    basename  = "REM_Cloud"
    tablename = "CustomList"

    data_dict = {}
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    for data in table.find():
        data_dict[data['acc_id']] = data['name']

    return data_dict


def QueryListData(client, key: str, stream_id: int, NameDict: dict):
        '''
        查询Stream数据
        '''
        cur_stream_id = stream_id
        list_data = []
        read_data = client.xread({key: stream_id}, scan_num)
        # 是否读取完毕
        if len(read_data) < 1 or len(read_data[0]) <= 1:
            # print(read_data)
            time.sleep(0.5)
            PrintLog("read {} get 0 data stream_id:{}".format(key, stream_id.decode()))
            return cur_stream_id, list_data
        
        list_stream_data = read_data[0][1]
        for stream_data in list_stream_data:
            cur_stream_id, data = stream_data
            str_data = data[b'value']
            try:
                dict_data = json.loads(str_data)
            except UnicodeDecodeError as err:
                PrintLog("UnicodeDecodeError:{}".format(err))
                continue
            except json.JSONDecodeError as errjson:
                PrintLog("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
                continue
            if dict_data['msg_type'] == 8 and dict_data['strategy'] == 1:
                if dict_data['account_id'] in NameDict.keys():
                    Name = NameDict[dict_data['account_id']]
                else:
                    Name = dict_data['account_id']
                list_data.append({'acc_id':dict_data['account_id'], 'time': dict_data['time'], 'name': Name, 'code': dict_data['code']})
            
        PrintLog("read {} get {}/{} data stream_id:{}".format(
            key, len(list_data), len(list_stream_data), stream_id.decode()))
        return cur_stream_id, list_data


# 查询客户最新调用策略
def QueryUsrStr(client, locat: int, NameDict: dict):
    ListName = 'userconfig'
    StrList = []
    list_data = client.lrange(ListName, locat, -1)
    parsed_data = []
    for item in list_data:
        try:
            parsed_data.append(json.loads(item))
        except json.JSONDecodeError as errjson:
            PrintLog("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue
        except Exception as err:
            PrintLog("UnicodeDecodeError:{}".format(err))
            continue
    for data in parsed_data:
        try:
            if data['strategy'] == 1 and data['open'] == 1:
                if data['account_id'] in NameDict.keys():
                    Name = NameDict[data['account_id']]
                else:
                    Name = data['account_id']
                if data['type'] == 5:
                    Msg = "手动买"
                elif data['type'] == 4:
                    Msg = f"封单{data['b1vol']}万股"
                elif data['type'] == 3:
                    Msg = f"压单{data['tradenum']}万股"
                else:
                    Msg = ""
                    
                StrList.append({'acc_id':data['account_id'], 'time': data['time'], 'name': Name, 'code': data['code'], 'msg': Msg})
        except Exception as e:
            continue

    locat += len(list_data)
    return StrList, locat


# 向mongo数据库插入数据
def Insert_List(client, basename: str, tablename: str, data_list: list):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    InSertNum = 0
    for item in data_list:
        try:
            table.insert_one(item)
            InSertNum += 1
        except:
            continue
    PrintLog("Insert {} usr_ord".format(InSertNum))


# 每天清除报单
def Clear_UsrOrd(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    # 判断数据表是否存在
    if table.estimated_document_count() > 0:
        table.delete_many({})
        print("delete data in {}-{}".format(basename, tablename))
    else:
        print("{}-{} not exsit or no data".format(basename, tablename))


def main():
    # 登陆redis
    _config = './config.ini'
    redis_sec_120 = 'redis-120'
    client_r = RedisLogin(_config, redis_sec_120)

    redis_sec_8 = 'redis-8'
    client_r_8 = RedisLogin(_config, redis_sec_8)

    redis_sec_bj = 'redis-bj'
    client_r_bj = RedisLogin(_config, redis_sec_bj)

    # 登陆mongo
    mongod_sec = 'mongo'
    client_m = MongoLogin(_config, mongod_sec)

    # 获取namedict
    NameDict = GetNameDict(client_m)

    basename  = 'REM_Cloud'
    tablename = 'Usr_Str_Code'

    locat_120 = 0
    locat_8   = 0
    locat_bj  = 0

    now = datetime.now()
    _start = datetime(now.year, now.month, now.day, 9 ,  5)
    _close = datetime(now.year, now.month, now.day, 17, 35)
    _end   = datetime(now.year, now.month, now.day, 23, 30)

    while now < _end:
        try:
            list_data_120, locat_120 = QueryUsrStr(client_r, locat_120, NameDict)
            list_data_8,   locat_8   = QueryUsrStr(client_r_8, locat_8, NameDict)
            list_data_bj,  locat_bj  = QueryUsrStr(client_r_bj, locat_bj, NameDict)
            list_data = list_data_120 + list_data_8 + list_data_bj
            if len(list_data) > 0:
                # 向mongoDB中插入数据
                Insert_List(client_m, basename, tablename, list_data)

        except redis.ConnectionError as err:
            # 发起redis重连
            PrintLog(err)
            client_r = RedisLogin(_config, redis_sec_120)
            client_r = RedisLogin(_config, redis_sec_8)
            client_r = RedisLogin(_config, redis_sec_bj)

        now = datetime.now()
        if now < _close and now > _start:
            # 盘中的时间,3s更新一次
            time.sleep(3)
        else:
            # 超过收盘时间,30min更新一次
            time.sleep(30 * 60)
    
    # 程序结束后清除当天报单
    Clear_UsrOrd(client_m, basename, tablename)


if __name__ == '__main__':
    main()