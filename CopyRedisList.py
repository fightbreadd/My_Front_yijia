from datetime import datetime
import configparser
import redis
import time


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


def CopyList(source_redis, target_redis):
    source_KeyName = 'StgLog'
    target_KeyName = 'StgLog'
    # 获取上次复制的索引位置，这里假设使用一个键来存储这个位置，例如 'last_index'
    last_index_key = 'last_index'
    last_index = target_redis.get(last_index_key)
    if last_index is None:
        last_index = 0  # 如果没有记录，从0开始
    else:
        last_index = int(last_index)
    
    # 读取源list从上次位置之后的数据
    data_to_copy = source_redis.lrange(source_KeyName, last_index, -1)
    data_to_copy = [x.decode('utf-8') for x in data_to_copy]  # 确保数据是字符串格式
    
    # 将数据写入目标list
    for item in data_to_copy:
        target_redis.rpush(target_KeyName, item)
    
    # 更新最后复制的索引位置为最新的索引（不包括最后一个元素）
    new_last_index = last_index + len(data_to_copy) - 1 if data_to_copy else last_index
    target_redis.set(last_index_key, new_last_index)
    
    print("{} Data copied successfully.".format(datetime.now()))


def main():
    # 登陆redis
    _config = './config.ini'
    redis_sec_8 = 'redis-8'
    client_r_8 = RedisLogin(_config, redis_sec_8)

    redis_sec_120 = 'redis-120'
    client_r_120 = RedisLogin(_config, redis_sec_120)

    while True:
        CopyList(client_r_8, client_r_120)

        time.sleep(3)


if __name__ == '__main__':
    main()
