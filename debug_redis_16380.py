import redis
import sys

# === 配置区域 ===
HOST = '47.107.144.129'
PORT = 16380
PASSWORD = 'mgprd@reprdspwd~' # 来自你的报错日志
DB = 0

def test_connection():
    print(f"[-] 正在尝试连接 Redis: {HOST}:{PORT} (DB={DB})...")
    print("[-] 设置连接超时时间为 5 秒，如果网络不通将快速报错...")

    try:
        # 建立连接对象
        # 注意：这里添加了 socket_connect_timeout，防止程序卡死
        client = redis.Redis(
            host=HOST,
            port=PORT,
            db=DB,
            password=PASSWORD,
            socket_connect_timeout=5, 
            socket_timeout=5,
            decode_responses=True  # 让返回结果直接是字符串
        )

        # 尝试发送 PING 命令
        print("[-] 发送 PING 命令...")
        response = client.ping()
        
        if response:
            print(f"[+] ✅ 连接成功！服务器响应: {response}")
            
            # 尝试获取一点服务器信息
            info = client.info('server')
            print(f"[+] Redis 版本: {info.get('redis_version')}")
            print(f"[+] 操作系统: {info.get('os')}")
        else:
            print("[!] 连接似乎建立了，但没有收到 PONG 响应。")

    except redis.exceptions.AuthenticationError:
        print("[x] ❌ 认证失败：密码错误。")
    except redis.exceptions.TimeoutError:
        print("[x] ❌ 连接超时：无法连接到服务器。")
        print("    可能原因：")
        print("    1. 目标服务器防火墙/安全组拦截了 16380 端口。")
        print("    2. 目标 Redis 没有绑定公网 IP (bind 127.0.0.1)。")
        print("    3. 你需要先建立 SSH 隧道才能访问该端口。")
    except redis.exceptions.ConnectionError as e:
        print(f"[x] ❌ 连接错误：{e}")
        # 检查是否是因为需要 SSL
        if "Connection reset by peer" in str(e):
             print("    提示：如果这是一个云 Redis，可能需要开启 SSL (ssl=True)。")
    except Exception as e:
        print(f"[x] ❌ 发生未预期的错误：{e}")

if __name__ == "__main__":
    test_connection()