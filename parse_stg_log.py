"""
消息列表 - 策略日志解析模块 (parse_stg_log.py)

解析 Redis usr_log Stream 数据，转换为前端模板所需的显示格式。
股票代码和股票名称分为独立两列。

使用方式：
    from parse_stg_log import parseUserMsg
    
    # 从Redis Stream读取数据
    entries = redis_client.xrange('usr_log', '-', '+', count=500)
    raw_data = [fields[b'user_log'] for _, fields in entries]
    
    # 解析（code从JSON内部的code字段自动提取）
    stg_log_list = parseUserMsg(raw_data, symbol_dict, account_dict)
    
    # 渲染模板
    return render_template('index.html', stg_log_list=stg_log_list, ...)
"""

import json
from datetime import datetime


# ========== 常量映射表 ==========


MSG_TYPES = {
    1: "策略日志", 
    2: "报单日志",
    3: "撤单日志",
    4: "错误日志", 
    5: "订单定位日志",
    6: "策略操作日志"
}


STG_CAT_MAP = {
    1: "买入",
    2: "卖出",
    3: "撤单",
    4: "资金划转",
}

# stg_name → 中文名映射（按新PDF策略描述文档）
STG_NAME_CN = {
    # ---- 买入策略 ----
    "BuyCaB2VolStrategy":    "集合买二量买入",       # 买入1
    "ReUplimit":             "破板回封买入",         # 买入2
    "MinTotalAskVol":        "涨停板压单扫板买入",    # 买入3
    "BuyByB1vol":            "买一量买入",           # 买入4
    "BuyClocking":           "定时定量买入",         # 买入6
    "BuyClockingProportion": "定时定比买入",         # 买入7
    "BuyWithUplimitPrice":   "涨停价买入",           # 买入8
    "B1vol2Order":           "快慢单买入",           # 买入11
    "QuickBuy":              "快捷买入",             # 买入12

    # ---- 卖出策略 ----
    "SellClocking":          "定时定量卖出",         # 卖出1
    "SellClockingProportion":"定时定比卖出",         # 卖出2
    "SellLowB1vol":          "低买一量卖出",         # 卖出4
    "SellFellowBigOrder":    "委卖跟单卖出",         # 卖出5
    "SellAtB1volReduce":     "封单下降比例卖出",      # 卖出6
    "OneClickSell":          "一键清仓卖出",         # 卖出10
    "QuickSell":             "快捷卖出",             # 卖出11

    # ---- 撤单策略 ----
    "CancelLowB1vol":        "低买一量撤单",         # 撤单1
    "CancelBySellOrder":     "现卖委托撤单",         # 撤单2
    "CancelAntiHeadshot":    "防爆头撤单",           # 撤单3
    "CancelClocking":        "自定义下降比例撤单",    # 撤单4
    "CancelReduceB1vol":     "3秒下降比例撤单",      # 撤单5
    "CancelB1volFallBack":   "极值回落撤单",         # 撤单6
    "CancelCallauction":     "集合竞价撤单",         # 撤单7
    "CancelManualSingle":    "委托界面手动撤单",      # 撤单8
    "CancelManualStrategy":  "策略关闭自动撤单",      # 撤单9
    "CancelManualBuy":       "撤单界面手动撤单",      # 撤单10
    "CancelAccurate":        "精准跟撤",             # 撤单11
    "CancelByTrade":         "成交撤单",             # 撤单12
}

# 买卖共用stg_name，需根据stg_cat区分的策略
_SHARED_STG_NAMES = {
    "CondPrice":  {1: "条件单买入",  2: "条件单卖出"},        # 买入9 / 卖出9
    "Downlimit":  {1: "跌停板买入",  2: "跌停板卖出"},        # 买入10 / 卖出8
    "Manual":     {1: "手动买入",    2: "手动卖出", 3: "手动撤单"},  # 买入5 / 卖出7
}

# (stg_cat, stg_type) → 中文名映射，当 stg_name 为空时按此表查找
_CAT_TYPE_CN = {
    # 买入策略 (stg_cat=1)
    (1, 1):  "集合买二量买入",
    (1, 2):  "破板回封买入",
    (1, 3):  "涨停板压单扫板买入",
    (1, 4):  "买一量买入",
    (1, 5):  "手动买入",
    (1, 6):  "定时定量买入",
    (1, 7):  "定时定比买入",
    (1, 8):  "涨停价买入",
    (1, 9):  "条件单买入",
    (1, 10): "跌停板买入",
    (1, 11): "快慢单买入",
    (1, 12): "快捷买入",
    # 卖出策略 (stg_cat=2)
    (2, 1):  "定时定量卖出",
    (2, 2):  "定时定比卖出",
    (2, 3):  "一键涨停价卖出",
    (2, 4):  "低买一量卖出",
    (2, 5):  "委卖跟单卖出",
    (2, 6):  "封单下降比例卖出",
    (2, 7):  "手动卖出",
    (2, 8):  "跌停板卖出",
    (2, 9):  "条件单卖出",
    (2, 10): "一键清仓卖出",
    (2, 11): "快捷卖出",
    # 撤单策略 (stg_cat=3)
    (3, 1):  "低买一量撤单",
    (3, 2):  "现卖委托撤单",
    (3, 3):  "防爆头撤单",
    (3, 4):  "自定义下降比例撤单",
    (3, 5):  "3秒下降比例撤单",
    (3, 6):  "极值回落撤单",
    (3, 7):  "集合竞价撤单",
    (3, 8):  "委托界面手动撤单",
    (3, 9):  "策略关闭自动撤单",
    (3, 10): "撤单界面手动撤单",
    (3, 11): "精准跟撤",
    (3, 12): "成交撤单",
}

WAY_MAP = {
    0: "未知",
    1: "逐笔",
    2: "建树",
    3: "10档快照",
    4: "大单",
    5: "订单前买一量",
    6: "成交回报",
    7: "手动",
}

ACTION_MAP = {
    0:  "关闭",
    1:  "开启",
    2:  "立即执行",
    3:  "修改参数",
    30: "策略退出",
    31: "自动关闭",
    32: "自动删除",
}

ERR_MAP = {
    0:  "成功",
    1:  "执行完毕",
    2:  "参数错误",
    3:  "未找到策略队列",
    4:  "未找到买入数据",
    5:  "未找到卖出数据",
    6:  "未找到撤单数据",
    7:  "未找到持仓数据",
    8:  "未找到策略",
    9:  "未找到交易API",
    10: "策略队列满",
    11: "策略类型错误",
    12: "策略状态错误",
    13: "重复启动",
    14: "重复执行",
    15: "价格笼子外·执行失败",
    16: "资金不足",
    17: "持仓不足",
    18: "发单失败",
    19: "不能立即执行",
    20: "线程冲突",
    21: "策略已关闭",
    22: "已发送预报单",
    23: "交易柜台转账错误",
    24: "未找到资金信息",
    25: "转账金额参数错误",
    26: "转账交易所参数错误",
}

# err_no 为这些值时算正常（不归为错误）
_NORMAL_ERR_NOS = {0, 1, 22}

# trans_strategy → 中文名映射
TRANS_STRATEGY_MAP = {
    1: "上海全",
    2: "深圳全",
    3: "平衡",
    4: "手动",
}


# ========== 内部辅助函数 ==========

def _get_op_type(item: dict) -> str:
    msg_type = item.get("msg_type", 0)
    stg_cat  = item.get("stg_cat", 0)

    if msg_type == 4:
        return "错误"

    if msg_type == 6:
        err_no = item.get("err_no")
        if err_no is not None and err_no not in _NORMAL_ERR_NOS:
            return "错误"

    if stg_cat == 1:
        return "买入"
    if stg_cat == 2:
        return "卖出"
    if stg_cat == 3:
        return "撤单"
    if stg_cat == 4:
        return "资金划转"

    if msg_type == 2:
        return "买入"
    if msg_type == 3:
        return "撤单"
    if msg_type == 5:
        return "买入"
    return "买入"


def _get_source_type(item: dict) -> str:
    return "前端消息" if item.get("msg_type") == 6 else "后端消息"


def _format_time(ts) -> str:
    try:
        dt = datetime.fromtimestamp(int(ts))
        return dt.strftime("%Y/%m/%d %H:%M:%S")
    except (ValueError, TypeError, OSError):
        return str(ts)


def _get_code_name(code: str, symbol_dict: dict) -> str:
    val = symbol_dict.get(code, code)
    if isinstance(val, dict):
        return val.get('name', code)
    return val


def _get_stg_cn_name(item: dict) -> str:
    stg_name = item.get("stg_name", "")
    stg_cat  = item.get("stg_cat", 0)
    stg_type = item.get("stg_type", 0)
    cat_prefix = STG_CAT_MAP.get(stg_cat, "")

    if stg_name in _SHARED_STG_NAMES:
        return _SHARED_STG_NAMES[stg_name].get(stg_cat, STG_NAME_CN.get(stg_name, stg_name))

    cn = STG_NAME_CN.get(stg_name)
    if cn:
        return cn

    cn2 = _CAT_TYPE_CN.get((stg_cat, stg_type))
    if cn2:
        return cn2

    if stg_name:
        return f"{cat_prefix}{stg_name}" if cat_prefix else stg_name
    return cat_prefix or "未知策略"


def _format_vol(val) -> str:
    if not isinstance(val, (int, float)):
        return str(val)
    val = int(val)
    if abs(val) >= 10000:
        wan = val // 10000
        remainder = val % 10000
        if remainder == 0:
            return f"{wan}万股"
        else:
            return f"{wan}万{remainder}股"
    return f"{val}股"


_EXCHANGE_CN = {
    "SZ":   "深圳",
    "SH":   "上海",
    "Main": "主柜",
    "MAIN": "主柜",
    "main": "主柜",
    "sz":   "深圳",
    "sh":   "上海",
}


def _parse_transfer_context(context_str: str) -> str:
    if not context_str:
        return ""

    parts = {}
    for item in context_str.split():
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k] = v

    out_ex = parts.get("OutEx", "")
    in_ex  = parts.get("InEx", "")
    amount_str = parts.get("Amount", "")

    out_cn = _EXCHANGE_CN.get(out_ex, out_ex)
    in_cn  = _EXCHANGE_CN.get(in_ex, in_ex)

    direction = ""
    if out_cn and in_cn:
        direction = f"从{out_cn}到{in_cn}"

    amount_text = ""
    if amount_str:
        try:
            amount = float(amount_str)
            wan = amount / 10000
            if wan == int(wan):
                amount_text = f"金额:{int(wan)}万"
            else:
                amount_text = f"金额:{wan:.2f}万"
        except ValueError:
            amount_text = f"金额:{amount_str}"

    return " ".join(filter(None, [direction, amount_text]))


def _parse_content(item: dict, code: str) -> str:
    msg_type = item.get("msg_type", 0)
    msg      = item.get("msg", {})
    user     = item.get("user", "")
    stg_name = item.get("stg_name", "")
    stg_cat  = item.get("stg_cat", 0)
    stg_id   = item.get("stg_id", "")
    cn_name  = _get_stg_cn_name(item)

    if not isinstance(msg, dict):
        msg = {}

    stg_id_str = f" stg_id:{stg_id}" if stg_id else ""

    # ---- 错误日志 (msg_type=4) ----
    if msg_type == 4:
        reason = item.get("reason", "未知错误")
        return f"{user}{stg_id_str} 错误: {reason}"

    # ---- 策略操作日志 (msg_type=6) ----
    if msg_type == 6:
        action_code = item.get("action")
        action  = ACTION_MAP.get(action_code, f"操作{action_code}")
        err_no  = item.get("err_no")

        err_msg = ""
        if err_no is not None and err_no not in _NORMAL_ERR_NOS:
            err_msg = ERR_MAP.get(err_no, f"错误码{err_no}")

        if stg_cat == 4:
            context_str = msg.get("context", "") if isinstance(msg, dict) else ""
            transfer_info = _parse_transfer_context(context_str)
            result = f"{user}{stg_id_str} {action}资金划转"
            if transfer_info:
                result += f" {transfer_info}"
            if err_msg:
                result += f" → {err_msg}"
            return result

        result = f"{user}{stg_id_str} {action}{cn_name}"
        if err_msg:
            result += f" → {err_msg}"
        return result

    # ---- 报单日志 (msg_type=2) ----
    if msg_type == 2:
        label = f"{cn_name}报单反馈" if stg_name and cn_name != "未知策略" else "报单反馈"
        parts = [f"{user}{stg_id_str}", label, code]
        if item.get("local_id"):
            parts.append(f"本地单号:{item['local_id']}")
        if item.get("sys_id"):
            parts.append(f"系统单号:{item['sys_id']}")
        return " ".join(parts)

    # ---- 撤单日志 (msg_type=3) ----
    if msg_type == 3:
        label = f"{cn_name}撤单反馈" if stg_name and cn_name != "撤单" and cn_name != "未知策略" else "撤单系统反馈"
        parts = [f"{user}{stg_id_str}", label, code]
        if item.get("local_id"):
            parts.append(f"本地单号:{item['local_id']}")
        if item.get("sys_id"):
            parts.append(f"系统单号:{item['sys_id']}")
        return " ".join(parts)

    # ---- 订单定位日志 (msg_type=5) ----
    if msg_type == 5:
        parts = [f"{user}{stg_id_str}", "订单定位", code]
        if item.get("local_id"):
            parts.append(f"本地单号:{item['local_id']}")
        if item.get("sys_id"):
            parts.append(f"系统单号:{item['sys_id']}")
        return " ".join(parts)

    # ---- 资金划转 (stg_cat=4) ----
    if stg_cat == 4:
        from_acc = msg.get("from", "")
        to_acc   = msg.get("to", "")
        parts = [f"{user}{stg_id_str}", "资金划转", code]
        if from_acc and to_acc:
            parts.append(f"从{from_acc}到{to_acc}")
        for key, label in [("vol", "数量"), ("price", "价格")]:
            if key in msg:
                parts.append(f"{label}:{msg[key]}")
        return " ".join(parts)

    # ---- 策略日志 (msg_type=1) ----
    if msg_type == 1:
        way_text = WAY_MAP.get(msg.get("way"), "")
        params = []

        if stg_name == "BuyCaB2VolStrategy":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "ReUplimit":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "totalaskvol" in msg:
                params.append(f"总卖量:{_format_vol(msg['totalaskvol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "MinTotalAskVol":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "totalaskvol" in msg:
                params.append(f"总卖量:{_format_vol(msg['totalaskvol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "BuyByB1vol":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "totalaskvol" in msg:
                params.append(f"总卖量:{_format_vol(msg['totalaskvol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name in ("BuyClocking", "BuyClockingProportion"):
            if "sxpr" in msg:
                params.append(f"s1pr:{msg['sxpr']}")
            if "cond_price" in msg:
                params.append(f"<= {msg['cond_price']}")
            if "send_vol" in msg:
                params.append(f"Vol:{_format_vol(msg['send_vol'])}")
            if "sended_vol" in msg and "target_vol" in msg:
                params.append(f"{_format_vol(msg['sended_vol'])}/{_format_vol(msg['target_vol'])}")

        elif stg_name == "BuyWithUplimitPrice":
            if "vol" in msg:
                params.append(f"Vol:[{msg['vol']}]")
            if "price" in msg:
                params.append(f"Price:{msg['price']}")

        elif stg_name == "B1vol2Order":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "totalaskvol" in msg:
                params.append(f"总卖量:{_format_vol(msg['totalaskvol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")
            if "times" in msg:
                params.append(f"次数:{msg['times']}")

        elif stg_name == "QuickBuy":
            if "vol" in msg:
                params.append(f"Vol:[{msg['vol']}]")
            if "price" in msg:
                params.append(f"Price:{msg['price']}")

        elif stg_name == "CondPrice":
            if "level" in msg:
                params.append(f"level:{msg['level']}")
            if "sxpr" in msg:
                params.append(f"s1pr:{msg['sxpr']}")
            if "bxpr" in msg:
                params.append(f"b1pr:{msg['bxpr']}")
            if "op" in msg and "cond_price" in msg:
                params.append(f"{msg['op']} {msg['cond_price']}")
            elif "cond_price" in msg:
                params.append(f"条件价:{msg['cond_price']}")

        elif stg_name == "Downlimit":
            if "s1pr" in msg:
                params.append(f"s1pr:{msg['s1pr']}")
            if "s1vol" in msg:
                params.append(f"s1vol:{_format_vol(msg['s1vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name in ("SellClocking", "SellClockingProportion"):
            if "bxpr" in msg:
                params.append(f"s1pr:{msg['bxpr']}")
            if "cond_price" in msg:
                params.append(f"<= {msg['cond_price']}")
            if "send_vol" in msg:
                params.append(f"Vol:{_format_vol(msg['send_vol'])}")
            if "sended_vol" in msg and "target_vol" in msg:
                params.append(f"{_format_vol(msg['sended_vol'])}/{_format_vol(msg['target_vol'])}")

        elif stg_name == "SellLowB1vol":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "SellFellowBigOrder":
            if "sell_vol" in msg:
                params.append(f"卖出量:{_format_vol(msg['sell_vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "SellAtB1volReduce":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "last_b1vol" in msg:
                params.append(f"前B1vol:{_format_vol(msg['last_b1vol'])}")
            if "ratio" in msg:
                params.append(f"X {msg['ratio']}%")

        elif stg_name in ("OneClickSell", "QuickSell"):
            if "vol" in msg:
                params.append(f"Vol:[{msg['vol']}]")
            if "price" in msg:
                params.append(f"Price:{msg['price']}")

        elif stg_name == "CancelLowB1vol":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "CancelBySellOrder":
            if "sell_vol" in msg:
                params.append(f"卖出量:{_format_vol(msg['sell_vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "CancelAntiHeadshot":
            if "front_vol" in msg:
                params.append(f"前买一量:{_format_vol(msg['front_vol'])}")
                if "b1vol" in msg:
                    params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
                if "cond_vol" in msg:
                    params.append(f"阈值:{_format_vol(msg['cond_vol'])}")
            elif "trade_time" in msg:
                params.append("成交撤单")
                if "end_time" in msg:
                    params.append(f"结束:{msg['end_time']}")

        elif stg_name == "CancelClocking":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "last_b1vol" in msg:
                params.append(f"< {_format_vol(msg['last_b1vol'])}")
            if "ratio" in msg:
                params.append(f"X {msg['ratio']}%")

        elif stg_name == "CancelReduceB1vol":
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "last_b1vol" in msg:
                params.append(f"< {_format_vol(msg['last_b1vol'])}")
            if "ratio" in msg:
                params.append(f"X {msg['ratio']}%")

        elif stg_name == "CancelB1volFallBack":
            if "max_b1vol" in msg:
                params.append(f"最大B1vol:{_format_vol(msg['max_b1vol'])}")
            if "b1vol" in msg:
                params.append(f"B1vol:{_format_vol(msg['b1vol'])}")
            if "ratio" in msg:
                params.append(f"X {msg['ratio']}%")

        elif stg_name == "CancelCallauction":
            if "cancel_vol" in msg:
                params.append(f"撤单量:{_format_vol(msg['cancel_vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "CancelAccurate":
            if "seq" in msg:
                params.append(f"seq:{msg['seq']}")
            if "side" in msg:
                params.append(f"方向:{msg['side']}")
            if "cancel_vol" in msg:
                params.append(f"撤单量:{_format_vol(msg['cancel_vol'])}")
            if "cond_vol" in msg:
                params.append(f"阈值:{_format_vol(msg['cond_vol'])}")

        elif stg_name == "CancelByTrade":
            if "trade_time" in msg:
                params.append(f"成交时间:{msg['trade_time']}")
            if "end_time" in msg:
                params.append(f"结束:{msg['end_time']}")

        elif stg_name in ("CancelManualSingle", "CancelManualStrategy", "CancelManualBuy"):
            pass

        elif stg_name == "Manual":
            if "vol" in msg:
                params.append(f"Vol:[{msg['vol']}]")
            if "price" in msg:
                params.append(f"Price:{msg['price']}")

        else:
            field_map = [
                ("b1vol",      "B1vol"),
                ("send_vol",   "发送量"),
                ("sended_vol", "已发量"),
                ("target_vol", "目标量"),
                ("cond_vol",   "阈值"),
                ("bxpr",       "买价"),
                ("sxpr",       "卖价"),
                ("cond_price", "条件价"),
                ("sell_vol",   "卖出量"),
                ("front_vol",  "前买一量"),
                ("ratio",      "比例"),
                ("vol",        "数量"),
                ("price",      "价格"),
            ]
            for key, label in field_map:
                if key in msg:
                    val = msg[key]
                    if isinstance(val, (int, float)) and key in ("b1vol", "send_vol", "sended_vol",
                                                                   "target_vol", "cond_vol", "sell_vol",
                                                                   "front_vol", "vol"):
                        params.append(f"{label}:{_format_vol(val)}")
                    else:
                        params.append(f"{label}:{val}")

        if "exec_over" in msg:
            params.append("✅已完成" if msg["exec_over"] else "⏳执行中")

        way_suffix = f"By {way_text}" if way_text and way_text != "未知" else ""

        result = f"{user}{stg_id_str} {cn_name} {code}"
        if params:
            result += " " + " ".join(params)
        if way_suffix:
            result += " " + way_suffix
        return result

    return f"{user}{stg_id_str} {json.dumps(msg, ensure_ascii=False)}" if msg else str(item)


# ========== 主入口函数 ==========

def parseUserMsg(raw_data, symbol_dict, account_dict, code_list=None):
    """解析Redis usr_log stream数据为前端显示格式

    Args:
        raw_data: JSON字符串列表（从Redis stream读取的user_log字段值）
        symbol_dict: 股票代码→名称映射字典
        account_dict: 账户ID→用户名映射字典
        code_list: (可选)股票代码列表，若不传则从JSON中的code字段提取
    """
    stg_log_list = []
    seen_keys = set()

    print(f"[parseUserMsg] 收到 {len(raw_data)} 条原始数据")
    for i, raw in enumerate(raw_data):
        try:
            data = json.loads(raw) if isinstance(raw, str) else json.loads(raw.decode('utf-8'))

            code = code_list[i] if code_list and i < len(code_list) else data.get("code", "")

            msg_type = data.get('msg_type', 0)

            if msg_type == 0 and 'stg_cat' in data:
                stg_cat = data.get('stg_cat', 0)
                if stg_cat == 3:
                    msg_type = 3
                elif stg_cat == 2:
                    msg_type = 2
                elif stg_cat == 4:
                    msg_type = 1
                else:
                    msg_type = 1
                data['msg_type'] = msg_type

            msg_type_name = MSG_TYPES.get(msg_type, "未知类型")

            account_id = data.get('acc_id') or data.get('account_id')
            account_name = account_dict.get(str(account_id), str(account_id))

            raw_time = data.get("time", 0)
            if raw_time == 0 or raw_time is None:
                msg = data.get("msg", {})
                if isinstance(msg, dict) and "atime" in msg:
                    raw_time = msg["atime"] // 1_000_000_000

            if msg_type != 6:
                continue

            action_code = data.get("action")
            if action_code not in (0, 1, 2, 3):
                continue

            stg_cat_val = data.get("stg_cat")
            if stg_cat_val == 4:
                dedup_key = (
                    account_id,
                    data.get("stg_id"),
                )
            else:
                dedup_key = (
                    data.get("time"),
                    account_id,
                    data.get("stg_id"),
                    code,
                    data.get("action"),
                    data.get("err_no"),
                    data.get("stg_name", ""),
                    data.get("stg_cat"),
                    data.get("stg_type"),
                )
            if dedup_key in seen_keys:
                if stg_cat_val == 4:
                    msg_data = data.get("msg", {})
                    context_str = msg_data.get("context", "") if isinstance(msg_data, dict) else ""
                    if context_str and "Amount" in context_str:
                        for idx, old in enumerate(stg_log_list):
                            if f"stg_id:{data.get('stg_id')}" in old.get("content", ""):
                                stg_log_list[idx]["content"] = _parse_content(data, code)
                                break
                continue
            seen_keys.add(dedup_key)

            parsed_data = {
                "msg_type": msg_type,
                "msg_type_name": msg_type_name,
                "account_id": account_id,
                "account_name": account_name,
                "code": "0" if data.get("stg_cat") == 4 else code,
                "code_name": "" if data.get("stg_cat") == 4 else _get_code_name(code, symbol_dict),
                "time": _format_time(raw_time),
                "user": data.get("user", account_name),
                "op_type": _get_op_type(data),
                "source_type": "后端消息",
                "content": _parse_content(data, code),
            }

            stg_log_list.append(parsed_data)

        except (json.JSONDecodeError, KeyError) as e:
            import traceback
            print(f"[parseUserMsg] 第{i}条解析失败: {type(e).__name__}: {e}")
            traceback.print_exc()
            continue
        except Exception as e:
            import traceback
            print(f"[parseUserMsg] 第{i}条未知错误: {type(e).__name__}: {e}")
            traceback.print_exc()
            continue
    stg_log_list.sort(key=lambda x: x['time'], reverse=True)
    print(f"[parseUserMsg] 解析完成，返回 {len(stg_log_list)} 条记录")
    return stg_log_list


# ========== mp_inst Redis Stream 解析模块 ==========

MP_BUY_STRATEGY_MAP = {
    1:  "集合买二量买入",
    2:  "破板回封买入",
    3:  "涨停板压单扫板买入",
    4:  "买一量买入",
    5:  "手动买入",
    6:  "定时定量买入",
    7:  "定时定比例买入",
    8:  "涨停价买入",
    9:  "条件单买入",
    10: "跌停板买入",
    11: "快慢单买入",
    12: "快捷买入",
}

MP_SELL_STRATEGY_MAP = {
    1:  "定时定量卖出",
    2:  "定时定比例卖出",
    3:  "一键涨停价卖出",
    4:  "低买一量卖出",
    5:  "委卖跟单卖出",
    6:  "封单下降比例卖出",
    7:  "手动卖出",
    8:  "跌停板卖出",
    9:  "条件单卖出",
    10: "一键清仓卖出",
    11: "快捷卖出",
}

MP_CANCEL_STRATEGY_MAP = {
    1:  "低于买一量撤单",
    2:  "现卖委托撤单",
    3:  "防爆头撤单",
    4:  "自定义下降比例撤单",
    5:  "3秒下降比例撤单",
    6:  "极值回落撤单",
    7:  "集合竞价撤单",
    8:  "委托界面手动撤单",
    9:  "策略关闭自动撤单",
    10: "撤单界面手动撤单",
    11: "精准跟撤",
    12: "成交撤单",
}

MP_TYPE_ACTION_MAP = {
    "create_task":         "启动",
    "stop_task":           "停止",
    "modify_task":         "修改",
    "cancel_task_orders":  "撤销全部订单",
    "cancel_order":        "撤销订单",
    "force_run_task":      "强制启动",
}

MP_VALID_TYPES = {"create_task", "stop_task", "modify_task", "cancel_task_orders", "cancel_order", "force_run_task"}

_MP_FOLLOW_MAP = {
    1: "买一价", 2: "买二价", 3: "买三价", 4: "买四价", 5: "买五价",
    6: "卖一价", 7: "卖二价", 8: "卖三价", 9: "卖四价", 10: "卖五价",
}


def _mp_format_price(val, precision=100) -> str:
    if val is None:
        return ""
    if isinstance(val, (int, float)) and precision and precision > 0:
        real_price = val / precision
        if real_price == int(real_price):
            return str(int(real_price))
        return f"{real_price:.2f}"
    return str(val)


def _mp_parse_buying_strategy(buying_strategy: dict, precision: int) -> tuple:
    strategy = buying_strategy.get("strategy", {})
    buying_st = strategy.get("buying_st", {})

    stg_id = buying_st.get("id", 0)
    params = buying_st.get("params", {})

    strategy_name = MP_BUY_STRATEGY_MAP.get(stg_id, f"买入策略{stg_id}")
    params_parts = _mp_extract_buy_params(params, stg_id, precision)

    cancel_parts = []
    cancelling_st = strategy.get("cancelling_st", [])
    if isinstance(cancelling_st, list):
        for cst in cancelling_st:
            cid = cst.get("id", 0)
            cname = MP_CANCEL_STRATEGY_MAP.get(cid, f"撤单{cid}")
            cancel_parts.append(cname)

    params_str = "，".join(params_parts) if params_parts else ""
    if cancel_parts:
        sep = "；撤单:" if params_str else "撤单:"
        params_str += sep + "+".join(cancel_parts)

    return "买入", strategy_name, params_str


def _mp_parse_selling_strategy(selling_strategy: dict, precision: int) -> tuple:
    strategy = selling_strategy.get("strategy", {})
    selling_st = strategy.get("selling_st", {})

    stg_id = selling_st.get("id", 0)
    params = selling_st.get("params", {})

    strategy_name = MP_SELL_STRATEGY_MAP.get(stg_id, f"卖出策略{stg_id}")
    params_parts = _mp_extract_sell_params(params, stg_id, precision)

    params_str = "，".join(params_parts) if params_parts else ""
    return "卖出", strategy_name, params_str


def _mp_extract_buy_params(params: dict, stg_id: int, precision: int) -> list:
    parts = []
    if not params:
        return parts

    follow = params.get("follow")
    if follow is not None:
        parts.append(_MP_FOLLOW_MAP.get(follow, f"跟价{follow}"))

    price = params.get("price")
    if price is not None:
        parts.append(_mp_format_price(price, precision))

    if stg_id == 1:
        b2vol = params.get("b2vol") or params.get("each_vol")
        if b2vol is not None:
            parts.append(f"买二量>={b2vol}")
    elif stg_id in (2, 4):
        b1vol = params.get("b1vol") or params.get("each_vol")
        if b1vol is not None:
            parts.append(f"买一量>={b1vol}")
    elif stg_id == 3:
        totalaskvol = params.get("totalaskvol") or params.get("each_vol")
        if totalaskvol is not None:
            parts.append(f"总卖量<={totalaskvol}")
    elif stg_id in (6, 7):
        each_vol = params.get("each_vol")
        if each_vol is not None:
            parts.append(f"每次{int(each_vol) * 100}股")
        interval = params.get("interval_ms")
        if interval is not None:
            parts.append(f"间隔{interval}ms")
        proportion = params.get("proportion")
        if proportion is not None:
            parts.append(f"比例{proportion}%")
    elif stg_id == 8:
        amount = params.get("amount")
        if amount is not None:
            if isinstance(amount, (int, float)) and amount >= 10000:
                parts.append(f"金额{amount/10000:.1f}万")
            else:
                parts.append(f"金额{amount}")
    elif stg_id == 9:
        op = params.get("op")
        cond_price = params.get("cond_price") or params.get("price")
        if op and cond_price is not None:
            parts.append(f"条件{op}{_mp_format_price(cond_price, precision)}")
    elif stg_id == 10:
        s1vol = params.get("s1vol")
        if s1vol is not None:
            parts.append(f"卖一量<{s1vol}")
    elif stg_id == 11:
        b1vol_1 = params.get("b1vol_1")
        b1vol_2 = params.get("b1vol_2")
        if b1vol_1 is not None:
            parts.append(f"买一量1={b1vol_1}")
        if b1vol_2 is not None:
            parts.append(f"买一量2={b1vol_2}")
    elif stg_id == 12:
        amount = params.get("amount")
        if amount is not None:
            parts.append(f"金额{amount}")
    else:
        each_vol = params.get("each_vol")
        if each_vol is not None:
            parts.append(f"每次{int(each_vol) * 100}股")
        interval = params.get("interval_ms")
        if interval is not None:
            parts.append(f"间隔{interval}ms")

    return parts


def _mp_extract_sell_params(params: dict, stg_id: int, precision: int) -> list:
    parts = []
    if not params:
        return parts

    follow = params.get("follow")
    if follow is not None:
        parts.append(_MP_FOLLOW_MAP.get(follow, f"跟价{follow}"))

    price = params.get("price")
    if price is not None:
        parts.append(_mp_format_price(price, precision))

    if stg_id in (1, 2):
        each_vol = params.get("each_vol")
        if each_vol is not None:
            parts.append(f"每次{int(each_vol) * 100}股")
        interval = params.get("interval_ms")
        if interval is not None:
            parts.append(f"间隔{interval}ms")
        proportion = params.get("proportion")
        if proportion is not None:
            parts.append(f"比例{proportion}%")
    elif stg_id == 4:
        b1vol = params.get("b1vol")
        if b1vol is not None:
            parts.append(f"买一量<{b1vol}")
    elif stg_id == 5:
        sell_vol = params.get("sell_vol")
        if sell_vol is not None:
            parts.append(f"卖委托>{sell_vol}")
    elif stg_id == 6:
        ratio = params.get("ratio")
        if ratio is not None:
            parts.append(f"比例{ratio}%")
    elif stg_id in (7, 11):
        vol = params.get("vol") or params.get("each_vol")
        if vol is not None:
            parts.append(f"数量{int(vol) * 100}股")
    elif stg_id == 9:
        op = params.get("op")
        cond_price = params.get("cond_price") or params.get("price")
        if op and cond_price is not None:
            parts.append(f"条件{op}{_mp_format_price(cond_price, precision)}")
    else:
        each_vol = params.get("each_vol")
        if each_vol is not None:
            parts.append(f"每次{int(each_vol) * 100}股")
        interval = params.get("interval_ms")
        if interval is not None:
            parts.append(f"间隔{interval}ms")

    return parts


def _mp_get_acc_names(acc_params: list, account_dict: dict) -> list:
    names = []
    if not isinstance(acc_params, list):
        return names
    for ap in acc_params:
        acc_id = ap.get("acc_id")
        if acc_id is not None:
            name = account_dict.get(str(acc_id), str(acc_id))
            if name not in names:
                names.append(name)
    return names


def parseMpInstStream(redis_client, symbol_dict: dict, account_dict: dict,
                      stream_key: str = "mp_inst",
                      cached_ids: set = None,
                      user_accounts_dict: dict = None) -> tuple:
    """
    user_accounts_dict: user_id(str/int) → {"acc_ids": [...], "acc_titles": [...]}
    用于当 param 内没有 acc_ids/acc_titles 时，通过 user_id 展开多账户。
    示例：
        {
            "1002": {
                "acc_ids":    [3, 22, 23, 24, 30],
                "acc_titles": ["苏劲", "付广南", "何晓风", "北京挚盟", "源飞一号"]
            }
        }
    """
    if cached_ids is None:
        cached_ids = set()

    stg_log_list = []

    now = datetime.now()
    today_str = now.strftime("%Y%m%d 000000")
    fmt = "%Y%m%d %H%M%S"
    dt_obj = datetime.strptime(today_str, fmt)
    today_zero_ms = int(dt_obj.timestamp()) * 1000

    try:
        min_id = str(today_zero_ms) + "-0"
        entries = redis_client.xrange(stream_key, min=min_id, max="+")
        print(f"[parseMpInstStream] mp_inst 读取到 {len(entries)} 条原始数据，min_id={min_id}")

        for i, (eid, fields) in enumerate(entries[:3]):
            print(f"[parseMpInstStream] 原始数据[{i}] eid={eid} fields={fields}")

        for entry_id, fields in entries:
            try:
                eid = entry_id.decode('utf-8') if isinstance(entry_id, bytes) else entry_id

                if eid in cached_ids:
                    continue
                cached_ids.add(eid)

                df = {}
                for k, v in fields.items():
                    dk = k.decode('utf-8') if isinstance(k, bytes) else k
                    dv = v.decode('utf-8') if isinstance(v, bytes) else v
                    df[dk] = dv

                inst_type = df.get("type", "")
                if inst_type not in MP_VALID_TYPES:
                    print(f"[parseMpInstStream] 跳过 eid={eid}，type={inst_type} 不在白名单")
                    continue

                task_id = df.get("task_id", "")
                timestamp = df.get("timestamp", "0")

                param_str = df.get("param", "{}")
                try:
                    param = json.loads(param_str)
                except json.JSONDecodeError:
                    print(f"[parseMpInstStream] param JSON解析失败 eid={eid}, param_str={param_str[:100]}")
                    continue

                code = param.get("code", "")
                code_name = param.get("name", "")
                if not code_name and code:
                    code_name = _get_code_name(code, symbol_dict)

                stock_info = param.get("stockInfo", {})
                precision = stock_info.get("precision", 100) if isinstance(stock_info, dict) else 100

                try:
                    ts_float = float(timestamp)
                    time_str = _format_time(int(ts_float))
                except (ValueError, TypeError):
                    time_str = ""

                # ---- 检测资金划转（trans_strategy 字段存在） ----
                trans_strategy = param.get("trans_strategy")
                if trans_strategy is not None:
                    # 解析资金划转类型
                    trans_cn = TRANS_STRATEGY_MAP.get(int(trans_strategy), f"划转策略{trans_strategy}")
                    action_cn = MP_TYPE_ACTION_MAP.get(inst_type, inst_type)

                    # 构建内容
                    content_parts = [f"{action_cn}资金划转，{trans_cn}"]
                    if task_id:
                        content_parts.append(f"task_id={task_id}")
                    content_body = "，".join(content_parts)

                    # 1. 优先检查 acc_ids 数组（多账户）
                    acc_ids    = param.get("acc_ids", [])
                    acc_titles = param.get("acc_titles", [])

                    # 2. 没有数组时，检查单个 acc_id
                    if not acc_ids:
                        single_acc_id = param.get("acc_id")
                        if single_acc_id is not None:
                            acc_id_int = int(single_acc_id)
                            acc_name   = account_dict.get(str(acc_id_int), str(acc_id_int))
                            acc_ids    = [acc_id_int]
                            acc_titles = [acc_name]
                            print(f"[parseMpInstStream] 资金划转 单个acc_id={single_acc_id} → {acc_name}")
                        # 不再通过 user_id 展开整个账户列表

                    if acc_ids and isinstance(acc_ids, list) and len(acc_ids) > 0:
                        for idx, acc_id in enumerate(acc_ids):
                            if isinstance(acc_titles, list) and idx < len(acc_titles):
                                acc_name = acc_titles[idx]
                            else:
                                acc_name = account_dict.get(str(acc_id), str(acc_id))

                            print(f"[parseMpInstStream] 资金划转 eid={eid} acc_id={acc_id} acc_name={acc_name}")
                            stg_log_list.append({
                                "msg_type": 6,
                                "msg_type_name": "策略操作日志",
                                "account_id": acc_id,
                                "account_name": acc_name,
                                "code": "",
                                "code_name": "",
                                "time": time_str,
                                "user": acc_name,
                                "op_type": "资金划转",
                                "source_type": "前端消息",
                                "content": content_body,
                            })
                    else:
                        # 3. 兜底：用 user_id 显示1条
                        user_id  = param.get("user_id", "")
                        user_str = account_dict.get(str(user_id), str(user_id))
                        print(f"[parseMpInstStream] 资金划转 兜底 user_id={user_id}")
                        stg_log_list.append({
                            "msg_type": 6,
                            "msg_type_name": "策略操作日志",
                            "account_id": user_id,
                            "account_name": user_str,
                            "code": "",
                            "code_name": "",
                            "time": time_str,
                            "user": user_str,
                            "op_type": "资金划转",
                            "source_type": "前端消息",
                            "content": content_body,
                        })
                    continue
                # ---- 普通买入 / 卖出策略 ----
                buying_strategy  = param.get("buying_strategy")
                selling_strategy = param.get("selling_strategy")

                op_type       = "买入"
                strategy_name = "未知策略"
                params_str    = ""
                acc_names     = []

                if selling_strategy and isinstance(selling_strategy, dict):
                    op_type, strategy_name, params_str = _mp_parse_selling_strategy(selling_strategy, precision)
                    acc_names = _mp_get_acc_names(selling_strategy.get("acc_params", []), account_dict)
                elif buying_strategy and isinstance(buying_strategy, dict):
                    op_type, strategy_name, params_str = _mp_parse_buying_strategy(buying_strategy, precision)
                    acc_names = _mp_get_acc_names(buying_strategy.get("acc_params", []), account_dict)

                if inst_type in ("cancel_task_orders", "cancel_order"):
                    op_type = "撤单"

                action_cn = MP_TYPE_ACTION_MAP.get(inst_type, inst_type)

                content_parts = [f"{action_cn}{strategy_name}"]
                if params_str:
                    content_parts.append(f"参数[{params_str}]")
                if task_id:
                    content_parts.append(f"task_id={task_id}")

                content_body = "，".join(content_parts)

                print(f"[parseMpInstStream] 解析成功 eid={eid} type={inst_type} code={code} acc_names={acc_names} op_type={op_type}")

                if acc_names:
                    for acc_name in acc_names:
                        stg_log_list.append({
                            "msg_type": 6,
                            "msg_type_name": "策略操作日志",
                            "account_id": acc_name,
                            "account_name": acc_name,
                            "code": code,
                            "code_name": code_name,
                            "time": time_str,
                            "user": acc_name,
                            "op_type": op_type,
                            "source_type": "前端消息",
                            "content": f"{content_body}",
                        })
                else:
                    user_id = param.get("user_id", "")
                    # 若 user_accounts_dict 有该 user_id 的账户列表，展开为多条
                    expanded = []
                    if user_accounts_dict:
                        user_info  = user_accounts_dict.get(str(user_id), {})
                        exp_ids    = user_info.get("acc_ids", [])
                        exp_titles = user_info.get("acc_titles", [])
                        for ei, eid_val in enumerate(exp_ids):
                            ename = exp_titles[ei] if ei < len(exp_titles) else account_dict.get(str(eid_val), str(eid_val))
                            expanded.append((eid_val, ename))
                    if not expanded:
                        user_str = account_dict.get(str(user_id), str(user_id))
                        expanded = [(user_id, user_str)]
                    print(f"[parseMpInstStream] acc_names为空，通过user_id={user_id}展开{len(expanded)}条")
                    for exp_acc_id, exp_acc_name in expanded:
                        stg_log_list.append({
                            "msg_type": 6,
                            "msg_type_name": "策略操作日志",
                            "account_id": exp_acc_id,
                            "account_name": exp_acc_name,
                            "code": code,
                            "code_name": code_name,
                            "time": time_str,
                            "user": exp_acc_name,
                            "op_type": op_type,
                            "source_type": "前端消息",
                            "content": f"{content_body}",
                        })

            except Exception as e:
                import traceback
                print(f"[parseMpInstStream] 解析失败 eid={entry_id}: {e}")
                traceback.print_exc()
                continue

    except Exception as e:
        import traceback
        print(f"[parseMpInstStream] 读取Stream失败: {e}")
        traceback.print_exc()

    print(f"[parseMpInstStream] 完成，返回 {len(stg_log_list)} 条")
    return stg_log_list, cached_ids


# ========== 测试 ==========

if __name__ == "__main__":
    test_data = [
        {"acc_id": 20, "stg_id": 218153, "code": "601975", "time": 1771983261,
         "exec_id": 10204004, "stg_cat": 2, "stg_type": 1, "msg_type": 1,
         "log_level": 1, "stg_name": "SellClocking", "user": "何晓风",
         "msg": {"way": 2, "send_vol": 20000, "sended_vol": 40000,
                 "target_vol": 304300, "bxpr": 4.17, "cond_price": 3.89, "exec_over": 0}},
        {"acc_id": 102, "stg_id": 27683, "code": "600231", "time": 1771983141,
         "stg_cat": 0, "stg_type": 0, "msg_type": 4, "log_level": 3,
         "stg_name": "", "user": "苏劲", "reason": "Exchange Error InExch:1 OntExch:2"},
        {"acc_id": 102, "stg_id": 27682, "code": "600231", "time": 1771983061,
         "stg_cat": 2, "stg_type": 9, "msg_type": 6, "log_level": 1,
         "stg_name": "SellClocking", "user": "张明远", "action": 1, "err_no": 0},
        {"acc_id": 20, "stg_id": 218500, "code": "002490", "time": 1772515602,
         "stg_cat": 3, "stg_type": 1, "msg_type": 6, "log_level": 1,
         "stg_name": "CancelLowB1vol", "user": "付广南", "action": 1, "err_no": 2},
        {"acc_id": 3, "stg_id": 51000, "code": "688118", "time": 1772501920,
         "stg_cat": 3, "stg_type": 1, "msg_type": 6, "log_level": 1,
         "stg_name": "CancelLowB1vol", "user": "源飞一号", "action": 1, "err_no": 1},
        {"acc_id": 3, "stg_id": 50712, "code": "603958", "time": 1771983200,
         "exec_id": 177, "stg_cat": 1, "stg_type": 4, "msg_type": 1,
         "log_level": 1, "stg_name": "BuyByB1vol", "user": "源飞一号",
         "msg": {"way": 1, "b1vol": 276200, "cond_vol": 130000}},
        {"acc_id": 20, "stg_id": 218200, "code": "603689", "time": 1772514652,
         "exec_id": 300, "stg_cat": 3, "stg_type": 5, "msg_type": 1,
         "log_level": 1, "stg_name": "CancelReduceB1vol", "user": "付广南",
         "msg": {"way": 2, "b1vol": 2631356, "last_b1vol": 2961856, "ratio": 90}},
        {"acc_id": 20, "stg_id": 218300, "code": "603689", "time": 1772514706,
         "exec_id": 400, "stg_cat": 1, "stg_type": 8, "msg_type": 1,
         "log_level": 1, "stg_name": "BuyWithUplimitPrice", "user": "付广南",
         "msg": {"way": 7, "vol": 31200, "price": 15.50}},
        {"acc_id": 100, "stg_id": 60001, "code": "300499", "time": 1772501774,
         "exec_id": 601, "stg_cat": 1, "stg_type": 9, "msg_type": 1,
         "log_level": 1, "stg_name": "CondPrice", "user": "北京挚盟",
         "msg": {"way": 7, "sxpr": 38.20, "cond_price": 38.20, "op": "<=", "level": 1}},
        {"acc_id": 100, "stg_id": 60002, "code": "300499", "time": 1772501775,
         "exec_id": 602, "stg_cat": 2, "stg_type": 9, "msg_type": 1,
         "log_level": 1, "stg_name": "CondPrice", "user": "北京挚盟",
         "msg": {"way": 7, "bxpr": 35.00, "cond_price": 35.00, "op": ">=", "level": 1}},
        {"acc_id": 3, "stg_id": 50800, "code": "002843", "time": 1772501716,
         "exec_id": 500, "stg_cat": 1, "stg_type": 6, "msg_type": 1,
         "log_level": 1, "stg_name": "BuyClocking", "user": "源飞一号",
         "msg": {"way": 7, "sxpr": 28.76, "cond_price": 28.90, "send_vol": 30000,
                 "sended_vol": 30000, "target_vol": 33400}},
        {"acc_id": 20, "stg_id": 218400, "code": "603689", "time": 1772515537,
         "stg_cat": 3, "stg_type": 10, "msg_type": 6, "log_level": 1,
         "stg_name": "CancelManualBuy", "user": "付广南", "action": 2, "err_no": 0},
        {"acc_id": 3, "stg_id": 50900, "code": "688118", "time": 1772501918,
         "stg_cat": 3, "stg_type": 8, "msg_type": 6, "log_level": 1,
         "stg_name": "CancelManualSingle", "user": "源飞一号", "action": 2, "err_no": 0},
        {"acc_id": 23, "stg_id": 201650, "code": "000000", "time": 1772603279,
         "stg_cat": 4, "stg_type": 4, "msg_type": 6, "log_level": 1,
         "err_no": 0, "user": "测试用户", "action": 1,
         "msg": {"context": "InEx=Main OutEx=SZ Amount=1000000.0000"}},
        {"acc_id": 23, "stg_id": 201651, "code": "000000", "time": 1772603280,
         "stg_cat": 4, "stg_type": 4, "msg_type": 6, "log_level": 1,
         "err_no": 0, "user": "测试用户", "action": 1,
         "msg": {"context": "InEx=SH OutEx=Main Amount=500000.0000"}},
        {"acc_id": 23, "stg_id": 201650, "code": "000000", "time": 1772603279,
         "stg_cat": 4, "stg_type": 4, "msg_type": 6, "log_level": 1,
         "err_no": 0, "user": "测试用户", "action": 1,
         "msg": {"context": "InEx=Main OutEx=SZ Amount=1000000.0000"}},
        {"acc_id": 20, "stg_id": 218400, "code": "603689", "time": 1772515537,
         "stg_cat": 3, "stg_type": 10, "msg_type": 6, "log_level": 1,
         "stg_name": "CancelManualBuy", "user": "付广南", "action": 2, "err_no": 0},
    ]

    test_dict = {
        "601975": "招商南油", "603958": "哈森股份", "600231": "凌钢股份",
        "603689": "皖天然气", "002843": "泰嘉股份", "300499": "高澜股份",
        "688118": "普元信息", "002490": "山东墨龙"
    }
    test_account_dict = {
        "20": "何晓风", "102": "苏劲", "3": "源飞一号", "100": "北京挚盟"
    }

    results = parseUserMsg(
        [json.dumps(d) for d in test_data],
        test_dict,
        test_account_dict
    )
    print(f"\n解析结果（共 {len(results)} 条）：")
    print("-" * 120)
    for r in results:
        print(f"[{r['time']}] {r['user']:6s} | {r['code']} {r['code_name']:6s} | {r['op_type']:4s} | {r['source_type']} | {r['content']}")

    # ---- 测试 trans_strategy 资金划转（模拟 mp_inst stream 数据）----
    print("\n\n=== 测试资金划转（trans_strategy） ===")
    test_mp_param = {
        "acc_ids":     [3, 22, 23, 24, 30],
        "acc_titles":  ["苏劲", "付广南", "何晓风", "北京挚盟", "源飞一号"],
        "name":        "sj_fgn_hxf_zm_yf",
        "user_id":     1002,
        "trans_strategy": 3,   # 3 = 平衡
    }
    # 模拟解析逻辑（直接调用内部逻辑，不走 Redis）
    trans_strategy_val = test_mp_param.get("trans_strategy")
    trans_cn = TRANS_STRATEGY_MAP.get(int(trans_strategy_val), f"划转策略{trans_strategy_val}")
    action_cn = MP_TYPE_ACTION_MAP.get("create_task", "create_task")
    content_body = f"{action_cn}资金划转，{trans_cn}，task_id=202386"

    acc_ids    = test_mp_param.get("acc_ids", [])
    acc_titles = test_mp_param.get("acc_titles", [])
    print(f"内容模板: {content_body}")
    print(f"将生成 {len(acc_ids)} 条记录：")
    for idx, acc_id in enumerate(acc_ids):
        acc_name = acc_titles[idx] if idx < len(acc_titles) else str(acc_id)
        print(f"  [{acc_name}] op_type=资金划转 | 前端消息 | {content_body}")