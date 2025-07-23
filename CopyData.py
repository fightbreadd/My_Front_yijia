from pymongo import MongoClient
import configparser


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


def GetBaseData(Table):
    datalist = []
    for doc in Table.find():
        DateLine = doc['send_time'].split(' ')[0].split('-')
        Date = int(DateLine[0] + DateLine[1] + DateLine[2])

        if Date > 20250715:
            datalist.append(doc)

    return datalist


def main():
    # 登陆120/8mongo
    _config = './config.ini'
    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    sec_8 = 'mongo-8'
    client_8 = MongoLogin(_config, sec_8)

    # 获取8服务器用户报单数据
    SourceTable = client_8['REM_Cloud']['userconfig']
    DataList = GetBaseData(SourceTable)

    # 指定47服务器表位置
    Table = client_47['Stock_Info']['userconfig']
    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    Table.insert_many(DataList)


if __name__ == '__main__':
    main()