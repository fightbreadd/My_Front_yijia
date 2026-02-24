from pymongo import MongoClient
from pymongo.errors import BulkWriteError
import configparser
from datetime import datetime,timezone,timedelta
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


def NanoWithoutNs_to_yyyymmddHHMMSS(Nano):
    # nanoseconds = Nano * 1000000000
    # seconds = nanoseconds / 1e9
    dt = datetime.fromtimestamp(Nano)
    # formatted_time = dt.strftime('%Y%m%d %H:%M:%S')
    return dt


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


def InsertUsrInfo(client):
    Usr_Info = [ 
        {"usr": "admin",   "passwd": "$2a$10$5QNoedQ2IAEflxDh..sGoep1GscSrZJMJAaZMXlLRbnlfIcIHmCzm", "userid":1,  "permlev": 0, "syslist": [1,2,3,4,5,6,7,8,9,10]},
        {"usr": 'test',    "passwd": "$2a$10$o/MvHU3hf/SHbUs7KF6gReogQAv6Shx19N8SRZv1vLZkU7klAbJ8C", 'userid':11, 'permlev': 1, 'syslist': []},  # 空syslist,需要手动配置
        {"usr": 'visitor', "passwd": "$2a$10$meE7hiWLBGk0DNG/7E4Cr.Jgoxu9BS/whxKiAoWRGByosTrykWPD.", 'userid':21, 'permlev': 2, 'syslist': []},  # 空syslist,需要手动配置
    ]

    Table = client["Front_Info"]["Usr_Info"]
    if Table.estimated_document_count() > 0:
        Table.delete_many({})

    try:
        # 4. 执行批量插入并获取返回值
        result = Table.insert_many(Usr_Info)
        print(f"共插入{len(result.inserted_ids)}条数据")
    except BulkWriteError as e:
        # 处理批量插入时的异常（比如重复键等）
        print("批量插入出错：", e.details)
    finally:
        # 关闭连接
        client.close()


def format_datetime(timestamp):
    try:
        if isinstance(timestamp, bytes):
            timestamp = timestamp.decode()

        ts = float(str(timestamp))
        if ts > 1_000_000_000_000:
            ts = ts / 1000.0

        # UTC 时间
        utc_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        # 转北京时间 UTC+8
        bj_dt = utc_dt.astimezone(timezone(timedelta(hours=8)))

        # 👉 打印 datetime 类型
        # print(
        #     f"[TIME DEBUG] value={bj_dt} | type={type(bj_dt)} | format=datetime(+08:00)"
        # )

        return bj_dt   # ✅ 直接返回 datetime 对象

    except Exception as e:
        # print(f"[format_datetime error] value={timestamp}, err={e}")
        return None


def main():
    # 配置MongoDB连接
    _config = './config.ini'
    sec_47  = 'mongo-47'
    # Client47 = MongoLogin(_config, sec_47)

    # print(NanoToHHMMSS(1753755521647076947))
    # print(date_Meth(1753755521647076947))

    # use_time = timeit.timeit(lambda: NanoToHHMMSS(1753755521647076947), number=1_000_000)
    # met_time = timeit.timeit(lambda: date_Meth(1753755521647076947), number=1_000_000)

    # print("usetime = {} {}".format(use_time, met_time))

    # start = time.perf_counter_ns()

    Code = "131810"

    print(Code.startswith("204"), Code[-3:])


if __name__ == '__main__':
    main()