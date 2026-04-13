import requests
import sys
import json
import io
from datetime import datetime

# 强制输出为 UTF-8，解决 Windows 控制台编码问题
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

BASE_URL = "http://localhost:5000/api"

def audit():
    alerts = []
    
    # 1. 检查 API 基础存活
    endpoints = {
        "/positions": "持仓状态机",
        "/market_overview": "市场概览",
        "/indices": "大盘指数",
        "/sectors": "行业板块",
        "/news": "实时快讯",
        "/p2": "市场阶段 (P2)"
    }
    
    for ep, name in endpoints.items():
        try:
            url = BASE_URL + ep
            # 对 /p2 特殊处理，它不需要 code 参数，但需要 Tushare 正常
            r = requests.get(url, timeout=10) # 增加超时时间，Tushare 可能慢
            if r.status_code != 200:
                alerts.append(f"ERROR {name} ({ep}) 响应异常: HTTP {r.status_code}")
                continue
            
            data = r.json()
            if not data.get('success'):
                alerts.append(f"ERROR {name} ({ep}) 业务逻辑报错: {data.get('error') or data.get('message')}")
                continue
            
            # 数据内容深度穿透
            if ep == "/market_overview":
                ov_data = data.get('data', {})
                if ov_data.get('up_count', 0) == 0 and ov_data.get('down_count', 0) == 0:
                    alerts.append(f"WARN 市场概览数据全为空 (可能是 latest_stocks.json 解析失败)")
            
            elif ep == "/indices":
                if not data.get('data'):
                    alerts.append(f"WARN 大盘指数数据缺失: data 为空")
            
            elif ep == "/sectors":
                if not data.get('top_gainers'):
                    alerts.append(f"WARN 行业板块数据缺失: top_gainers 为空")
            
            elif ep == "/news":
                news_list = data.get('data', [])
                if not news_list:
                    alerts.append(f"WARN 实时新闻流中断")
                elif any("接口调用受限" in n.get('title', '') for n in news_list):
                    alerts.append(f"WARN Tushare 新闻接口受限 (IP 过载)")
            
            elif ep == "/positions":
                # dashboard.py 中 api_positions 返回的是 data 键名
                if not data.get('data'):
                    alerts.append(f"WARN 持仓数据为空 (请检查状态机文件内容)")
            
            elif ep == "/p2":
                p2_data = data.get('data', {})
                if p2_data.get('phase') == '数据缺失':
                    alerts.append(f"WARN P2 市场阶段判断因 Tushare 数据缺失失效")

        except Exception as e:
            alerts.append(f"EXCEPTION {name} ({ep}) 访问失败: {str(e)}")

    if alerts:
        print("--- DASHBOARD AUDIT ALERTS ---")
        for alert in alerts:
            print(alert)
        sys.exit(1)
    else:
        print(f"SUCCESS Dashboard 数据源健康巡检通过 - {datetime.now().strftime('%H:%M:%S')}")
        sys.exit(0)

if __name__ == "__main__":
    audit()
