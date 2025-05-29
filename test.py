import re
 
# 定义你的模式，只捕获括号内的数字
pattern = r's(\d+)pr'
# 示例字符串
test_str = "s2pr"
match = int(re.findall(pattern, test_str)[0])

print(match)