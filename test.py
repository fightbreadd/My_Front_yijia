_list = [
    {'001-091215':{1:1, 2:2, 3:3}},
    {'002-081325':{1:2, 2:3, 3:4}},
    {'003-101816':{1:3, 2:4, 3:5}},
    {'004-101010':{1:4, 2:5, 3:6}}
]

# 定义排序函数
def get_last_six_digits(item):
    key = list(item.keys())[0]
    return int(key.split('-')[1])

# 对列表进行排序
_list.sort(key=get_last_six_digits)

for item in _list:
    print(item)