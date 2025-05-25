from datetime import datetime
import configparser
import redis
import time
import logging
from typing import Optional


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


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def copy_redis_list_incrementally(
    source_key: str,
    target_key: str,
    source_redis,
    target_redis,
    sleep_interval: float = 3.0,
    stop_when_empty: bool = False,
) -> None:
    """
    从源 Redis 列表增量复制元素到目标 Redis 列表
    
    参数:
        source_key: 源列表的键名
        target_key: 目标列表的键名
        source_redis: 源 Redis client
        target_redis: 目标 Redis client
        sleep_interval: 每次复制后的休眠时间（秒）
        stop_when_empty: 当源列表为空时是否停止复制
    """

    # 复制次数
    iteration = 0
    # 时间控制
    now = int(datetime.now().strftime("%H%M%S"))
    
    while now < 235000:
        try:
            # 配置上一次复制到的位置
            Last_Locat = 0
        
            # 复制次数+1
            iteration += 1
            
            # 获取当前源列表长度
            list_length = source_redis.llen(source_key)
            
            if list_length == 0:
                logger.info(f"源列表 '{source_key}' 为空")
                if stop_when_empty:
                    logger.info("配置了 stop_when_empty=True,停止复制")
                    break
                else:
                    logger.info(f"休眠 {sleep_interval} 秒后继续检查")
                    time.sleep(sleep_interval)

                    now = int(datetime.now().strftime("%H%M%S"))
                    continue
            
            # 计算本次要复制的元素范围
            start = Last_Locat
            
            # 获取元素
            elements = source_redis.lrange(source_key, start, -1)
            
            if not elements:
                logger.info("无新增元素或空列表,跳过本次循环")
                time.sleep(sleep_interval)
                now = int(datetime.now().strftime("%H%M%S"))
                continue
            
            # 将元素添加到目标列表
            with target_redis.pipeline() as pipe:
                for element in elements:
                    pipe.rpush(target_key, element)
                pipe.execute()
            
            # 从源列表中删除已复制的元素
            # source_redis.ltrim(source_key, end + 1, -1)
            
            logger.info(f"第 {iteration} 次复制完成: 从 '{source_key}' 复制 {len(elements)} 个元素到 '{target_key}'")
            
            # 如果设置了休眠时间，则休眠
            if sleep_interval > 0:
                time.sleep(sleep_interval)

            # 更新时间和最后一次复制的位置
            Last_Locat += len(elements)   
            now = int(datetime.now().strftime("%H%M%S"))
        except Exception as e:
            logger.error(f"复制过程中发生错误: {str(e)}", exc_info=True)
            now = int(datetime.now().strftime("%H%M%S"))
            continue
    
    # 关闭 Redis 连接
    source_redis.close()
    target_redis.close()
    logger.info("Redis 连接已关闭")


def main():
    # 登陆redis
    _config = './config.ini'
    redis_sec_8 = 'redis-8'
    client_r_8 = RedisLogin(_config, redis_sec_8)

    redis_sec_120 = 'redis-120'
    client_r_120 = RedisLogin(_config, redis_sec_120)

    # 执行增量复制
    copy_redis_list_incrementally(
        source_key='StgLog',
        target_key='StgLog',
        source_redis=client_r_8,
        target_redis=client_r_120,
        sleep_interval=3.0,
        stop_when_empty=False,
    )    


if __name__ == '__main__':
    main()
