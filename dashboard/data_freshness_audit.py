import os
import time
import requests
from datetime import datetime

LATEST_STOCKS = r"D:\stock_report_system\latest_stocks.json"
FEISHU_WEBHOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/1ec3c90b-c744-4ca8-9041-2da16ad8ccf3"

def audit_freshness():
    if not os.path.exists(LATEST_STOCKS):
        send_alert("⚠️ [数据审计报警] latest_stocks.json 文件不存在！系统行情已断流。")
        return

    mtime = os.path.getmtime(LATEST_STOCKS)
    diff_min = (time.time() - mtime) / 60
    
    print(f"[{datetime.now()}] Data age: {diff_min:.1f} minutes.")
    
    if diff_min > 30:
        send_alert(f"🚨 [数据审计报警] 行情数据已过期 {diff_min:.1f} 分钟！超过 30 分钟预警阈值。请检查 Tushare 更新任务。")

def send_alert(msg):
    try:
        requests.post(FEISHU_WEBHOOK, json={
            "msg_type": "text",
            "content": {"text": msg}
        }, timeout=10)
    except:
        pass

if __name__ == "__main__":
    audit_freshness()
