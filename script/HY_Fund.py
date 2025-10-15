from pymongo import MongoClient
import configparser
import pandas as pd


ACC_DICT = {
    14: "昊阳2号",
    15: "昊阳1号",
    17: "昊阳3号_苏州",
    18: "昊阳3号_上海",
    19: "昊阳6号",
    20: "华彩1号",
    21: "天源汇通",
    27: "昊阳5号",
}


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


def GetHYFund(client):
    Table = client["TradeTerminal"]["HaoY"]

    FundList = []

    for data in Table.find():
        if data['acc_id'] in ACC_DICT.keys():
            Name = ACC_DICT[data['acc_id']]
        else:
            Name = data['acc_id']
        Fund = data['asset'] / 10000
        Equity = data['equity'] / 10000

        FundList.append({"日期": data['date'], "账户": Name, "资金": Fund, "权益": Equity})

    df = pd.DataFrame( FundList)

    return df


def main():
    # 登陆120/47mongo
    _config = './script/config.ini'
    sec_47 = 'mongo-47'
    client_47 = MongoLogin(_config, sec_47)

    df = GetHYFund(client_47)

    df.to_csv("./script/EquityHY.csv", encoding='gbk', float_format='%.2f')


if __name__ == '__main__':
    main()