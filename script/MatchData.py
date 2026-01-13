import redis
import configparser
import json
import time


REDIS_STREAMKEY_DICT = {
    b'config'  : [],
    b'log'     : [], 
    b'position': {"PastHold": {}, "Hold": {}},
    b'asset'   : [],
}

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


def PrintLog(context: str, flush=False):
    timestr = time.strftime("%Y-%m-%d %H:%M:%S ", time.localtime())
    print(timestr, context, flush=flush)


def QueryStreamData(client, key: str, stream_id: int):
    '''
    查询Stream数据
    '''
    cur_stream_id = stream_id
    list_data = []
    read_data = client.xread({key: stream_id})
    # 是否读取完毕
    if len(read_data) < 1 or len(read_data[0]) <= 1:
        time.sleep(0.5)
        PrintLog("read {} get 0 data stream_id:{}".format(key, stream_id.decode()))
        return cur_stream_id, list_data
    
    messages = read_data[0][1]
    for msg_id, msg_data in messages:
        try:
            msg_key = next(iter(msg_data.keys()))
            if msg_key == b'position':
                Value   = json.loads(msg_data[msg_key].decode('utf-8'))
                AccNo   = Value["acc_no"]
                Code    = Value["code"]
                HoldKey = AccNo + "_" + Code
                InitVol = int(Value["init_vol"])
                CurVol  = int(Value["cur_vol"])
                # 构造昨仓
                if InitVol > 0 and HoldKey not in REDIS_STREAMKEY_DICT[msg_key]['PastHold'].keys(): 
                    AccID   = Value["acc_id"]
                    REDIS_STREAMKEY_DICT[msg_key]['PastHold'][HoldKey] = {"acc_no": AccNo, "code": Code, "codename": "测试昨仓", "vol": InitVol}
                # 构造今仓
                if CurVol - InitVol > 0:
                    REDIS_STREAMKEY_DICT[msg_key]['Hold'][HoldKey] = {"acc_no": AccNo, "code": Code, "codename": "测试今仓", "vol": CurVol - InitVol}
                
            elif msg_key in REDIS_STREAMKEY_DICT.keys():
                # print(msg_id, json.loads(msg_data[msg_key].decode('utf-8')))
                REDIS_STREAMKEY_DICT[msg_key].append(json.loads(msg_data[msg_key].decode('utf-8')))
            else:
                continue
        except UnicodeDecodeError as err:
            PrintLog("UnicodeDecodeError:{}".format(err))
            continue
        except json.JSONDecodeError as errjson:
            PrintLog("Problematic JSON:{}".format(errjson.doc[errjson.pos:errjson.pos+50]))  # 打印出错的 JSON 部分
            continue
        
        # print(log_data)
        
    # PrintLog("read {} get {}/{} data stream_id:{}".format(key, len(list_data), len(list_stream_data), stream_id.decode()))
    return cur_stream_id


def MatchData(client, StreamName):
    streamid = 0
    streamid = QueryStreamData(client, StreamName, streamid)

    for key, value in REDIS_STREAMKEY_DICT[b'position']['PastHold'].items():
        print(key, value)

    print()
    for key, value in REDIS_STREAMKEY_DICT[b'position']['Hold'].items():
        print(key, value)

def main():
    # 登陆redis
    _config = './script/config.ini'
    _sec    = 'redis-47'
    _client = RedisLogin(_config, _sec)

    StreamName = "pp_data"
    MatchData(_client, StreamName)


if __name__ == '__main__':
    main()