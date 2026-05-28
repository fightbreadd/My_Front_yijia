import redis

# 如果有密码，加上 password 参数
r = redis.Redis(host='127.0.0.1', port=26380, db=0, password='mgprd@reprdspwd~')

print("ping:", r.ping())
print("dbsize:", r.dbsize())
print("exists:", r.exists('mp_inst'))