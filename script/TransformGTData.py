from pymongo import MongoClient, UpdateOne
from datetime import datetime
import configparser
import pandas as pd
import time
import sys
import os
import csv
import logging


# 设置更新间隔
NotTradeSleep = 120
TradeSleep    = 30


def setup_logger(log_file: str = "mongo_operations.log") -> logging.Logger:
    """配置日志记录器，同时输出到文件和控制台"""
    # 创建日志器
    logger = logging.getLogger("mongo_bulk_upsert")
    logger.setLevel(logging.INFO)
    
    # 确保日志目录存在
    log_dir = os.path.dirname(log_file)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir)
    
    # 配置文件处理器
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    
    # 配置控制台处理器
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    
    # 配置日志格式
    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s", 
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    
    # 添加处理器
    if not logger.handlers:
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
    
    return logger


# 登陆MongoDB
def MongoLogin(config: str, sec: str, logger: logging.Logger = None):
    conf = configparser.ConfigParser()
    conf.read(config)

    # 登录行情数据库
    server = conf.get(sec, "server")
    port = conf.getint(sec, "port")
    user = conf.get(sec, "user")
    pwd = conf.get(sec, "pwd")
    if user and pwd:
        url = 'mongodb://{}:{}@{}:{}'.format(user, pwd, server, port)
    else:
        url = 'mongodb://{}:{}/'.format(server, port)
    if logger:
        logger.info("登录MongoDB, url={}".format(url))
    else:
        print(url)
    client  = MongoClient(url)

    return client


def Analysis_File(file):
    data = []
    
    with open(file, 'r', encoding='utf-8', errors='replace') as f:
        reader = csv.DictReader(f)
        
        for row_num, row in enumerate(reader, 2):  # 行号从2开始(标题行是1)
            try:
                _ = row['客户端单号'].encode('utf-8').decode('utf-8')
            except UnicodeDecodeError:
                # 如果解码失败，将name列设为空或标记
                row['客户端单号'] = '[乱码已忽略]'
                print(f"行 {row_num} 的name列存在乱码,已处理")
            
            data.append(row)
    
    # 转换为DataFrame
    return pd.DataFrame(data)


# 提取柜台时间
def PickGTTime(ID: str, msg: str):
    NodeNum = int(ID) - 1
    UpperrMsg = msg.upper()
    if NodeNum == 1:
        return int(UpperrMsg.split("CLIENTTOREM:")[1])
    elif NodeNum == 2:
        if UpperrMsg.find("CLIENTTOREM2") > 0:
            return int(UpperrMsg.split("CLIENTTOREM2:")[1])
        elif UpperrMsg.find("CLIENTTOREM_2") > 0:
            return int(UpperrMsg.split("CLIENTTOREM_2:")[1])
        else:
            return 0
    else:
        return 0


def PickWGTime(ID: str, msg: str):
    NodeNum = int(ID) - 1
    UpperrMsg = msg.upper()
    GTtoWGMsg = UpperrMsg.split('|')[0]
    WGtoGTMsg = UpperrMsg.split('|')[1]

    if NodeNum == 1:
        return int(GTtoWGMsg.split("REMTOTDGW:")[1]), int(WGtoGTMsg.split("TDGWTOREM:")[1])
    elif NodeNum == 2:
        if GTtoWGMsg.find("REMTOTDGW2") > 0:
            GTtoWG = int(GTtoWGMsg.split("REMTOTDGW2"))
        elif GTtoWGMsg.find("REMTOTDGW_2") > 0:
            GTtoWG = int(GTtoWGMsg.split("REMTOTDGW_2"))
        else:
            GTtoWG = 0

        if WGtoGTMsg.find("TDGWTOREM2") > 0:
            WGtoGT = int(WGtoGTMsg.split("TDGWTOREM2"))
        elif WGtoGTMsg.find("TDGWTOREM_2") > 0:
            WGtoGT = int(WGtoGTMsg.split("TDGWTOREM_2"))
        else:
            WGtoGT = 0

        return GTtoWG, WGtoGT
    else:
        return 0, 0


def GetAllTime(ID: str, msg: str):
    # 处理节点和大小写
    NodeNum = int(ID) - 1
    UpperrMsg = msg.upper()
    Line = UpperrMsg.split('|')
    GTtime = 0
    GTtoWGMsg = 0
    WGtoGTMsg = 0
    for idx in range(len(Line)):
        if NodeNum == 1:
            # 节点1(无特殊符号)
            if Line[idx].find("REMTOTDGW") > 0:
                GTtoWGMsg = int(Line[idx].split("REMTOTDGW:")[1])
            elif Line[idx].find("TDGWTOREM") > 0:
                WGtoGTMsg = int(Line[idx].split("TDGWTOREM:")[1])
            elif Line[idx].find("CLIENTTOREM") > 0:
                GTtime = int(Line[idx].split("CLIENTTOREM:")[1])
        elif NodeNum == 2:
            # 节点2(存在特殊符号)
            if Line[idx].find("REMTOTDGW2") > 0:
                GTtoWGMsg = int(Line[idx].split("REMTOTDGW2:")[1])
            elif Line[idx].find("REMTOTDGW_2") > 0:
                GTtoWGMsg = int(Line[idx].split("REMTOTDGW_2:")[1])
            elif Line[idx].find("TDGWTOREM2") > 0:
                WGtoGTMsg = int(Line[idx].split("TDGWTOREM2:")[1])
            elif Line[idx].find("TDGWTOREM_2") > 0:
                WGtoGTMsg = int(Line[idx].split("TDGWTOREM_2:")[1])
            elif Line[idx].find("CLIENTTOREM2") > 0:
                GTtime = int(Line[idx].split("CLIENTTOREM2:")[1])
            elif Line[idx].find("CLIENTTOREM_2") > 0:
                GTtime = int(Line[idx].split("CLIENTTOREM_2:")[1])

    return GTtime, GTtoWGMsg, WGtoGTMsg


def GetYMD(df):
    # 找出预埋单
    # 预埋单报单 + 拒绝单
    df_YMD_GT = df[df['柜台单号'].isna()]
    # 网关收发
    df_YMD_WG = df[df['资金账户'].isna()]
    
    YMD_Dict = {}
    for _, row in df_YMD_GT.iterrows():
        key = f"{row['股票代码']}-{row['数量']}"
        RecvTime = PickGTTime(row['\ufeff链路ID'], row['采集点'])
        YMD_Dict[key] = {'acc_no': row['资金账户'], 'code': row['股票代码'],  'local_id': row['客户端单号'], 
                         'Vol': int(row['数量']), 'recvns': RecvTime}

    for _, row in df_YMD_WG.iterrows():
        key = f"{row['股票代码']}-{int(int(row['数量'])/100)}"
        if key in YMD_Dict.keys():
            GTtoWG, WGtoGT = PickWGTime(row['\ufeff链路ID'], row['采集点'])
            YMD_Dict[key]['sendns'] = GTtoWG
            YMD_Dict[key]['acptns'] = WGtoGT
    
    Final_Dict = {}
    for key, value in YMD_Dict.items():
        if len(value) > 5: 
            Market = '1' if value['code'][0] == '6' else '2'
            Key = value['acc_no'] + '_' + Market + '_' + value['local_id']
            Final_Dict[Key] = value

    return Final_Dict


def TransFormGTData(log: str, StartLine: int):
    if not os.path.exists(log):
        print("{} not exist".format(log))
        return
    
    df = Analysis_File(log)
    df = df[StartLine - 1 :]
    # 剔除卖单
    df = df[df['柜台方向'].apply(lambda x: x == '0' or x == '1')]
    df = df[df['网关方向'].apply(lambda x: x != '0' or x == '1')]
    # 填补股票代码
    df['股票代码'] = df['股票代码'].apply(lambda x: str(x).zfill(6))
    # 处理预埋单
    YMD_Dict = GetYMD(df)

    # 剔除预埋单
    df = df[df['资金账户'].notna()]

    # 处理一般订单
    Ord_Dict = {}
    for _, row in df.iterrows():
        Market = '1' if row['股票代码'][0] == '6' else '2'
        Key = row['资金账户'] + '_' + Market + '_' + row['客户端单号']
        if Key not in YMD_Dict.keys():
            # 拒绝单数量处理(柜台和网关倍率不一致)
            Vol = int(int(row['数量'])/100) if pd.notna(row['柜台单号']) else int(row['数量'])
            GTtime, GTtoWG, WGtoGT = GetAllTime(row['\ufeff链路ID'], row['采集点'])
            Ord_Dict[Key] = {'acc_no': row['资金账户'], 'code': row['股票代码'], 'local_id': row['客户端单号'], 
                             'Vol': Vol, 'recvns': GTtime, 'sendns': GTtoWG, 'acptns': WGtoGT}
        else:
            Ord_Dict[Key] = YMD_Dict[Key]

    for key, value in Ord_Dict.items():
        if value['code'] == '002476':
            print(key, value)

    return Ord_Dict


def UpdatetoMongoDB(Table, OrdDict: dict, logger: logging.Logger = None): 
    # 构建批量操作列表
    operations = []
    for key, value in OrdDict.items():
        if not isinstance(value, dict):
            continue
        if '_id' not in value:
            value['_id'] = key
            
        operations.append(
            UpdateOne(
                filter={'_id' : value['_id']},
                update={'$set': value},
                upsert=True
            )
        )
    
    # 执行批量操作
    if operations:
        try:
            result = Table.bulk_write(operations, False)
            log_msg = (
                f"操作结果: 总文档 {len(OrdDict)} 个 | "
                f"有效操作 {len(operations)} 个 | "
                f"插入 {result.upserted_count} 个 | "
                f"更新 {result.modified_count} 个"
            )

            if logger:
                logger.info(log_msg)
            else:
                print(log_msg)
                
        except Exception as e:
            print(f"批量操作失败: {e}")
    else:
        if logger:
            logger.info("没有有效的文档可操作")
        else:
            print("没有有效的文档可操作")


def main():
    if len(sys.argv) < 2:
        date = datetime.now().strftime("%Y%m%d")
    else:
        date = sys.argv[1]

    # 配置日志
    LogPath = './log/{}.log'.format(date)
    logger = setup_logger(LogPath)
    logger.info("===== 开始执行上传柜台信息 =====")

    # 获取配置
    _config = './script/config.ini'
    sec = 'main'
    conf = configparser.ConfigParser()
    conf.read(_config)
    try:
        Test = bool(conf.get(sec, "Is_Test"))
    except Exception as e:
        Test = False
    IsTest = Test
    
    # 登录Mongod
    sec = 'mongo-120'
    clien_120 = MongoLogin(_config, sec, logger=logger)
    # 为本次程序赋值表名
    Table = clien_120['REM_Record'][date]
    
    log = './script/GT_Data/Eag_{}.csv'.format(date)

    now = int(datetime.now().strftime("%H%M%S"))
    start = 90100   # 设置开始时间为9:01:00
    end   = 151000  # 设置结束时间为15:10:00
    StartLine = 1   # 设置读取数据起始行

    if IsTest:
        try:
            OrdDict = TransFormGTData(log, StartLine)
            # UpdatetoMongoDB(Table, OrdDict, logger=logger)
        except Exception as e:
            logger.error(f"程序运行出错: {str(e)}")
    else:
        while now < end:
            if now < start:
                time.sleep(NotTradeSleep)
            else:
                try:
                    OrdDict = TransFormGTData(log, StartLine)
                    UpdatetoMongoDB(Table, OrdDict, logger=logger)
                except Exception as e:
                    logger.error(f"程序运行出错: {str(e)}")

                time.sleep(TradeSleep)
        
            now = int(datetime.now().strftime("%H%M%S"))
        
        # 超过设定时间后再执行一次退出
        try:
            OrdDict = TransFormGTData(log, StartLine)
            UpdatetoMongoDB(Table, OrdDict, logger=logger)
        except Exception as e:
            logger.error(f"程序运行出错: {str(e)}")

    logger.info("===== 操作结束 =====")
    

if __name__ == "__main__":
    main()