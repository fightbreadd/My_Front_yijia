from pymongo import MongoClient
import configparser
from datetime import datetime
import timeit
import time
import bcrypt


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


def GetUsrOrd(client, basename, tablename):
    table  = client.get_database(basename).get_collection(tablename) 
    TestSymbolList = ['000001', '600000']
    data_list = []
    # 方向为买入
    for data in table.find({"side": 1}):
        # 剔除测试订单
        if data['code'] in TestSymbolList:
            continue
        # 剔除acc_no不正确的订单
        if len(data['account_no']) <= 0:
            continue
        OrdTime = data['order_time'].strftime('%H%M%S')
        # 获取exec_id
        if 'exec_id' in data.keys():
            exec_id = data['exec_id']
        else:
            exec_id = -1
        if 'cancel_exec_id' in data.keys():
            clx_exec_id = data['cancel_exec_id']
        else:
            clx_exec_id = -1
        data_list.append({'code': data['code'], 'account_no': data['account_no'], 'exec_id': exec_id, 'clx_exec_id': clx_exec_id,
                          'state': data['order_state'], 'order_time': int(OrdTime), 'local_id': data['order_id'], 'vol': data['vol']})
        
    for item in data_list:
        if item['code'] == '001287' and item['account_no'] == '02709900326501':
            print(item)



 

def NanoToHHMMSS(nanoseconds):
    s = nanoseconds // 1_000_000_000
    h, r = divmod(s, 3600)
    h = h % 24 + 8
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def date_Meth(nanoseconds):
    seconds = nanoseconds / 1e9
    local_time_tuple = time.localtime(seconds)
    return time.strftime('%H:%M:%S', local_time_tuple)


def check_passwd(user_password):
    # 假设这是从数据库中获取的哈希值
    stored_hash = b'$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm' 
    
    
    # 将用户输入的密码转换为字节串，并与存储的哈希值进行比较
    user_password_bytes = user_password.encode('utf-8')
    
    # 使用bcrypt.checkpw()来验证密码
    if bcrypt.checkpw(user_password_bytes, stored_hash):
        print("密码匹配")
    else:
        print("密码不匹配")


def main():
    # 配置MongoDB连接
    # _config = './config.ini'
    # sec_17 = 'mongo-17'
    # ClientLocal = MongoLogin(_config, sec_17)

    # print(NanoToHHMMSS(1753755521647076947))
    # print(date_Meth(1753755521647076947))

    # use_time = timeit.timeit(lambda: NanoToHHMMSS(1753755521647076947), number=1_000_000)
    # met_time = timeit.timeit(lambda: date_Meth(1753755521647076947), number=1_000_000)

    # print("usetime = {} {}".format(use_time, met_time))

    check_passwd('123456')


if __name__ == '__main__':
    main()