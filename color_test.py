from flask import Flask, render_template

app = Flask(__name__)

@app.route('/')
def index():
    userColors = [
        '#FF0000',  # 红色
        '#32CD32',  # 草绿色
        '#0000FF',  # 蓝色
        '#808080',  # 灰色
        '#FF00FF',  # 品红色
        '#00FFFF',  # 青色
        '#FF8C00',  # 暗橙色
        '#6600FF',  # 紫色
        '#006400',  # 深绿色
        '#9932CC',  # 暗紫色
        '#8B0000',  # 深红色
        '#006666',  # 深青色
        '#666600',  # 橄榄色
        '#FFFF00',  # 黄色
        '#FF1493',  # 深粉色

        '#FFA500',  # 橙色
        '#4682B4',  # 钢蓝色
        '#9370DB',  # 紫罗兰色
        '#A0522D',  # 赭石色
        '#FFD700',  # 金色
        '#1E90FF',  # 亮蓝色
        '#808000',  # 橄榄色
        '#4B0082',  # 靛青色
        '#483D8B',  # 藏青色
        '#FF6600',  # 橙色
        '#DA70D6',  # 淡紫色
        '#2E8B57',  # 森林绿
        '#00FF00',  # 绿色
        '#008B8B',  # 暗青色
        '#D2B48C',  # 米色
    ]
    return render_template('color_index.html', colors=userColors)

if __name__ == '__main__':
    app.run(debug=True)    