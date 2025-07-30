# 展示报单SnapShot部分测试
from flask import Flask, render_template,jsonify
import threading

app = Flask(__name__)

UplimitSnapShot = []

def update_snapshot():
    global UplimitSnapShot

    UplimitSnapShot = [
        {"001257-093230": {'VolList': [1, 2, 3, 4, 5, 6, 7],         "user1": [{'msg': 'test_11'}, [1, 2]], "user2": [{'msg': 'test_21'}, [3, 6]]}},
        {"600125-102418": {'VolList': [11, 12, 13, 14, 15, 16, 17],  "user1": [{'msg': 'test_12'}, [11, 12]], "user2": [{'msg': 'test_22'}, [15, 17]]}},
        {"300324-132856": {'VolList': [21, 22, 23, 24, 25, 26, 27],  "user1": [{'msg': 'test_13'}, [24, 27]], "user2": [{'msg': 'test_23'}, [21, 25]]}},
    ]

    return UplimitSnapShot


threads = [
    # 线程8 更新所有用户排单及涨停队列
    threading.Thread(target=update_snapshot),
]


# 启动各个线程
for thread in threads:
    thread.daemon = True
    thread.start()

# 定义主页路由，渲染HTML模板
@app.route('/')
def index():

    return render_template('index_snapshot.html', snap_list = UplimitSnapShot)

if __name__ == '__main__':
    app.run(debug=True)


@app.route('/get_uplimit_snapshot')
def get_uplimit_snapshot():
    return jsonify(UplimitSnapShot)
