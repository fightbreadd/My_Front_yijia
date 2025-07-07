from pymongo import MongoClient as mc
import configparser
import redis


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


def TestMongo(client, basename, tablename):
    db = client.get_database(basename)
    table = db.get_collection(tablename)

    print("Get Mongo Num={}".format(table.count_documents({})))


def TestRedis(client):
    # 获取2期订单报撤明细
    list_data = client.lrange('StgLog', 0, -1)
    print("Get RedisNum ={}".format(len(list_data)))


def main():
    # 登陆47mongo
    _config = './config.ini'
    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    # 登陆47redist
    redis_sec = 'redis-47'
    client_r_47 = RedisLogin(_config, redis_sec)

    basename    = 'UST_Cloud'
    tablename   = 'uplimit_snapshot'
    TestMongo(client_47, basename, tablename)

    TestRedis(client_r_47)


if __name__ == '__main__':
    main()