from pymongo import MongoClient as mc
import configparser
import redis


def MongoLogin(config: str, sec: str):
    conf = configparser.ConfigParser()
    conf.read(config)

    # 登录行情数据库
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    user = conf.get(sec, "user")
    pwd = conf.get(sec, "pwd")
    uri = 'mongodb://{}:{}@{}:{}'.format(user, pwd, server, port)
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


def GetUnNormal(client, basename: str, tablename: str):
    db = client.get_database(basename)
    table = db.get_collection(tablename)
    
    if table.estimated_document_count() > 0:
        pass
    else:
        print("base={} table={} not exist".format(basename, tablename))
        return
    
    # 获取100/100类型set
    Stock_Set = set()
    for data in table.find():
        if data['code_type'] == 100 or data['code_type'] == 101:
            Stock_Set.add(data['code'])

    return Stock_Set


def ToRedis(client, ListName: str, CodeSet: set):
    acc = 8
    code_type = 7
    RpushNum = 0
    for item in CodeSet:
        conf_str = "\"account_id\":{},\"strategy\":11,\"type\":11,\"code\":\"{}\",\"code_type\":{},\"open\":1".format(acc, item, code_type)
        conf_str = "{" + conf_str + "}"
        client.rpush(ListName, conf_str)
        RpushNum += 1

    print("insert {} data to {} over".format(RpushNum, ListName))
    

def main():
    # 登陆MongoDB
    mongo_config = './config.ini'
    mongo_sec = 'mongo'
    client_m = MongoLogin(mongo_config, mongo_sec)

    # 登陆redis
    redis_config = './config.ini'
    redis_sec = 'redis'
    client_r = RedisLogin(redis_config, redis_sec)

    # 获取100/101类型股票
    BaseName  = 'LC_Test'
    TableName = 'stocklist'
    CodeSet = GetUnNormal(client_m, BaseName, TableName)

    # 向redis写出
    ListName = 'userconfig'
    ToRedis(client_r, ListName, CodeSet)


if __name__ == "__main__":
    main()