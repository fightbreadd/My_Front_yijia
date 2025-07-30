# 展示柜台数据部分测试
from flask import Flask, render_template

app = Flask(__name__)


def update_gtdata():
    GTDataList = [
        {'usr': '苏州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100021', 'Vol': 291500, 'Time': '14:59:51', 
        'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 635, '回报时间': 2.356},
        {'usr': '成都', 'code': '000558', 'CodeName': '天府文旅', 'local_id': '100026', 'Vol': 322100, 'Time': '14:59:51', 
        'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 325, '回报时间': 3.256},
        {'usr': '成都', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100023', 'Vol': 291800, 'Time': '14:59:51', 
        'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 711, '回报时间': 2.856},
        {'usr': '贵州', 'code': '300872', 'CodeName': '天阳科技', 'local_id': '100028', 'Vol': 291500, 'Time': '14:59:51', 
        'QuoteNs': 0, 'RecvNs': 225951455, 'SendNs': 225952090, 'AcptNs': 228208358, '行情到柜台': 0, '穿柜台时间': 123, '回报时间': 2.546},
    ]

    return GTDataList


# 定义主页路由，渲染HTML模板
@app.route('/')
def index():
    GTDataList = update_gtdata()

    return render_template('index_gtdata.html', gtdata = GTDataList)

if __name__ == '__main__':
    app.run(debug=True)