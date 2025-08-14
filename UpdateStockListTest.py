# 上传StockList部分测试
from flask import Flask, render_template, jsonify, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError
import configparser
import threading
import time
import pandas as pd
from io import BytesIO
import uuid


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


app = Flask(__name__)

StockListLen = {"Ver2": 0, "Ver3": 0}
upload_lock  = threading.Lock()  # 确保上传操作的线程安全

# 全局变量：跟踪上传任务状态（线程安全）
upload_tasks = {}
task_lock = threading.Lock()  # 保护upload_tasks的线程锁

# 登陆47mongo
_config = './config.ini'
sec_47 = 'mongo-47'
client_47 = MongoLogin(_config, sec_47)

def update_stocklist():
    global StockListLen

    while True:
        try:
            with upload_lock:
                StockListLen['Ver2'] = client_47['Stock_Info']['StockList_2'].count_documents({})
                StockListLen['Ver3'] = client_47['Stock_Info']['StockList_3'].count_documents({})
        except Exception as e:
            print(f"Error updating snapshot: {e}")
        
        time.sleep(1.5)  # 每1.5秒检查一次


def validate_csv_columns(period, df):
    """验证CSV是否包含所需的列"""
    # 定义各周期所需的列
    if period == '2期':
        required_columns = ['symbol', 'type']
    elif period == '3期':
        required_columns = ['symbol', 'temp']
    else:
        return pd.DataFrame(), False, "无效的按钮"
    
    # 检查所需列是否都在DataFrame中
    missing_columns = [col for col in required_columns if col not in df.columns]
    
    if missing_columns:
        return pd.DataFrame(), False, f"缺少必要的列：{', '.join(missing_columns)}"
    else:
        df = df[required_columns].copy()

        value_counts = df['symbol'].value_counts()
        # 筛选出重复的值（出现次数大于1）
        duplicates = value_counts[value_counts > 1].index.tolist()

        if len(duplicates) > 0:
            return pd.DataFrame(), False, f"以下代码存在重复项:{duplicates}"

        df['_id'] = df['symbol'].astype(int)

        return df, True, "验证通过"


def process_csv_file(period, df):
    """处理上传的CSV文件并存储到数据库"""
    # 确定要操作的集合
    collection_name = f'StockList_{period[0]}'  # 从"2期"或"3期"中提取数字
    collection = client_47['Stock_Info'][collection_name]

    df, Verfy, msg = validate_csv_columns(period, df)
    if not Verfy:
        return Verfy, msg
    
    collection.delete_many({})
    
    try:
        data = df.to_dict('records')
        
        # 批量插入数据
        if data:
            result = collection.insert_many(data)
            msg = f"成功插入 {len(result.inserted_ids)} 条数据到 {period} 数据库"
            return True, msg
        else:
            msg = f"{period} 代码表为空"
            return False, msg      
    except PyMongoError as e:
        error_msg = f"MongoDB操作失败 {str(e)}"
        return False, error_msg
    

threads = [
    # 线程9 更新用户上传代码表
    threading.Thread(target=update_stocklist),
]

# 启动各个线程
for thread in threads:
    thread.daemon = True
    thread.start()

# 定义主页路由，渲染HTML模板
@app.route('/')
def index():
    return render_template('index_stocklist.html', stocklist = StockListLen)


@app.route('/updateStockList')
def update_stock_list():
    return jsonify(StockListLen)


@app.route('/upload', methods=['POST'])
def upload_file():
    """处理文件上传"""
    if 'file' not in request.files:
        return jsonify({"success": False, "message": "未找到文件"})
    
    file = request.files['file']
    period = request.form.get('period')
    
    if not period or period not in ['2期', '3期']:
        return jsonify({"success": False, "message": "无效的按钮"})
    
    if file.filename == '':
        return jsonify({"success": False, "message": "未选择文件"})
    
    if file and file.filename.endswith('.csv'):
    
        try:
            # 读取文件内容，尝试支持多种编码
            file_binary = BytesIO(file.stream.read())
            try:
                df = pd.read_csv(file_binary, encoding='gbk')
            except UnicodeDecodeError:
                file_binary.seek(0)  # 重置文件指针
                df = pd.read_csv(file_binary, encoding='utf-8')
            
            # 生成唯一任务ID
            task_id = str(uuid.uuid4())
            # 初始化任务状态
            with task_lock:
                upload_tasks[task_id] = {
                    'status': 'processing',
                    'message': f"{period}代码表正在上传处理中"
                }
            
            # 处理CSV文件（带任务ID跟踪）
            def process_and_update(task_id):
                with upload_lock:  # 确保与更新线程互斥
                    success, message = process_csv_file(period, df)
                # 更新任务状态
                with task_lock:
                    if success:
                        upload_tasks[task_id] = {
                            'status': 'success',
                            'message': message
                        }
                    else:
                        upload_tasks[task_id] = {
                            'status': 'failure',
                            'message': message
                        }
                # 30秒后清理任务（避免内存泄漏）
                threading.Timer(30, lambda: upload_tasks.pop(task_id, None)).start()
            
            threading.Thread(target=process_and_update, args=(task_id,)).start()
            return jsonify({
                "success": True, 
                "task_id": task_id,
                "message": "文件上传中，请稍候..."
            })
        except Exception as e:
            return jsonify({"success": False, "message": f"上传失败: {str(e)}"})
    else:
        return jsonify({"success": False, "message": "请上传CSV格式的文件"})
    

# 新增路由：查询上传任务状态
@app.route('/get_upload_status/<task_id>')
def get_upload_status(task_id):
    with task_lock:
        if task_id in upload_tasks:
            return jsonify(upload_tasks[task_id])
        else:
            return jsonify({
                'status': 'invalid', 
                'message': '任务ID不存在'
            })


if __name__ == '__main__':
    app.run(debug=True)
