from datetime import datetime
import configparser
import redis
import time
import json


scan_num = 100


def PrintLog(context: str, flush=False):
    timestr = time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime())
    print(timestr, context, flush=flush)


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


def QueryStream(client, key: str, stream_id: int, NameDict: dict):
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

            print(str_data)

            if dict_data['msg_type'] == 8 and dict_data['strategy'] == 1:
                if dict_data['account_id'] in NameDict.keys():
                    Name = NameDict[dict_data['account_id']]
                else:
                    Name = dict_data['account_id']
                _id = dict_data['account_id'] * 1000000 + int(dict_data['code'])
                list_data.append({'_id': _id, 'acc_id':dict_data['account_id'], 'time': dict_data['time'], 'name': Name, 'code': dict_data['code']})
            
        PrintLog("read {} get {}/{} data stream_id:{}".format(
            key, len(list_data), len(list_stream_data), stream_id.decode()))
        return cur_stream_id, list_data


# 查询客户最新调用策略
def QueryUsrStr(client, stream_id, NameDict: dict):
    stream_name = 'notification'
    cur_stream_id, list_data = QueryStream(client, stream_name, stream_id, NameDict)
    stream_id = cur_stream_id

    return stream_id, list_data


def main():
    # 登陆redis
    _config = './config.ini'
    redis_sec_120 = 'redis-120'
    client_r = RedisLogin(_config, redis_sec_120)

    stream_id_120 = b'0-0'

    NameDict = {}

    stream_id_120, list_data_120 = QueryUsrStr(client_r, stream_id_120, NameDict)

    for item in list_data_120:
        print(item)
           
          
if __name__ == '__main__':
    main()