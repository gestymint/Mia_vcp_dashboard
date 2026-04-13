# -*- coding: utf-8 -*-
"""
每日评分归档脚本
每次运行 vcp_realtime_fast.py 后，自动将当日评分归档到带日期的 parquet 文件
避免用当天 API 数据覆盖历史日期
"""
import pandas as pd
import os
import sys
from datetime import datetime

TRADE_DATE = '20260410'  # 当前归档日期

def archive_scores():
    cache_dir = r'D:\stock_report_system\backtest_cache'

    # 读取主评分文件
    main_path = os.path.join(cache_dir, 'scores_fullmarket.parquet')
    if not os.path.exists(main_path):
        print(f"[ERROR] 主评分文件不存在: {main_path}")
        return

    df = pd.read_parquet(main_path)

    # 过滤出目标日期
    date_col = 'date_str' if 'date_str' in df.columns else 'trade_date'
    if date_col not in df.columns:
        print(f"[ERROR] 无法确定日期列，当前列: {df.columns.tolist()}")
        return

    df_date = df[df[date_col] == TRADE_DATE]
    print(f"归档日期: {TRADE_DATE}, 记录数: {len(df_date)}")

    if len(df_date) == 0:
        print("[WARN] 该日期无数据，跳过归档")
        return

    # 生成归档路径
    archive_path = os.path.join(cache_dir, f'scores_{TRADE_DATE}.parquet')
    df_date.to_parquet(archive_path, index=False)
    print(f"归档完成: {archive_path}")

    # 更新归档索引
    index_path = os.path.join(cache_dir, 'scores_archive_index.json')
    import json
    archive_index = {}
    if os.path.exists(index_path):
        try:
            with open(index_path, 'r') as f:
                archive_index = json.load(f)
        except Exception:
            archive_index = {}

    archive_index[TRADE_DATE] = {
        'file': f'scores_{TRADE_DATE}.parquet',
        'count': len(df_date),
        'archived_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'source': 'vcp_realtime_fast.py (stk_factor API)',
        'note': 'stk_factor API only returns latest data, this is data as of trade_date'
    }

    with open(index_path, 'w', encoding='utf-8') as f:
        json.dump(archive_index, f, indent=2, ensure_ascii=False)

    print(f"索引已更新: {index_path}")
    print("\n当前归档索引:")
    for date, info in sorted(archive_index.items()):
        print(f"  {date}: {info['count']} 条记录 ({info['file']})")


if __name__ == '__main__':
    if len(sys.argv) > 1:
        TRADE_DATE = sys.argv[1]
    archive_scores()
