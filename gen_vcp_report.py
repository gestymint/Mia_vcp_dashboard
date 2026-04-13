"""
生成 VCP1.1 HTML 报告（standalone 版）
从 vcp_picks_today.json 读取今日选股结果
"""
import json, os, sys
sys.stdout.reconfigure(encoding='utf-8')

def generate():
    picks_path = r'D:\stock_report_system\backtest_cache\vcp_picks_today.json'
    if not os.path.exists(picks_path):
        print("[ERROR] vcp_picks_today.json not found")
        return

    with open(picks_path, encoding='utf-8') as f:
        data = json.load(f)

    trade_date = data.get('trade_date', 'N/A')
    date_display = f"20{trade_date[:2]}-{trade_date[2:4]}-{trade_date[4:]}"
    picks = data.get('picks', [])
    total = data.get('total_picks', len(picks))

    # 评分分布
    bins = [0, 40, 60, 80, 89, 100, 200]
    labels = ['<40', '40-60', '60-80', '80-89', '89-100', '>100']
    score_vals = [p['score'] for p in picks]
    dist = {l: 0 for l in labels}
    for s in score_vals:
        for i, lo in enumerate(bins[:-1]):
            if lo <= s < bins[i+1]:
                dist[labels[i]] += 1
                break

    # HTML
    html = f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>VCP1.1 今日选股报告 {date_display}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 40px; background: #1a1a2e; color: #eee; }}
h1 {{ color: #e94560; }}
h2 {{ color: #0f3460; background: #16213e; padding: 8px; border-radius: 4px; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
th {{ background: #0f3460; padding: 10px; text-align: center; }}
td {{ padding: 8px; text-align: center; border-bottom: 1px solid #333; }}
tr:hover {{ background: #16213e; }}
.score-high {{ color: #e94560; font-weight: bold; }}
.score-mid {{ color: #f39c12; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 12px; }}
.b-red {{ background: #e94560; }} .b-orange {{ background: #f39c12; }}
.b-blue {{ background: #3498db; }} .b-gray {{ background: #555; }}
.summary {{ display: flex; gap: 20px; margin: 20px 0; }}
.card {{ background: #16213e; padding: 20px; border-radius: 8px; flex: 1; }}
.card h3 {{ margin: 0 0 10px 0; color: #e94560; }}
.card p {{ font-size: 28px; margin: 0; }}
.param {{ font-size: 13px; color: #aaa; margin-top: 5px; }}
.legend {{ margin-top: 30px; font-size: 13px; color: #888; }}
.legend span {{ margin-right: 20px; }}
</style>
</head>
<body>
<h1>VCP1.1 今日选股报告</h1>
<div class="summary">
  <div class="card">
    <h3>数据日期</h3>
    <p>{date_display}</p>
    <div class="param">最近交易日</div>
  </div>
  <div class="card">
    <h3>候选股数量</h3>
    <p>{total}</p>
    <div class="param">80分以上（白皮书标准89+）</div>
  </div>
  <div class="card">
    <h3>最高评分</h3>
    <p>{max(score_vals) if score_vals else 0}</p>
    <div class="param">无100分上限</div>
  </div>
</div>

<h2>评分分布</h2>
<table>
<tr>
  <th>区间</th><th><40</th><th>40-60</th><th>60-80</th><th>80-89</th><th>89-100</th><th>>100</th>
</tr>
<tr>
  <td>数量</td>
  <td>{dist['<40']}</td><td>{dist['40-60']}</td><td>{dist['60-80']}</td>
  <td class="score-mid">{dist['80-89']}</td>
  <td class="score-high">{dist['89-100']}</td>
  <td>{dist['>100']}</td>
</tr>
</table>

<h2>候选股详情（按评分降序）</h2>
<table>
<tr>
  <th>代码</th><th>评分</th><th>trend</th><th>mom</th><th>vol</th><th>pos</th>
  <th>close</th><th>MA5</th><th>MA10</th><th>MA20</th>
  <th>ADR%</th><th>VCP5%</th><th>量比</th><th>距MA20%</th>
</tr>
"""
    for p in picks:
        score_badge = 'b-red' if p['score'] >= 89 else ('b-orange' if p['score'] >= 80 else 'b-gray')
        mom_detail = f"{p['mom_adr']}+{p['mom_vcp']}"
        html += f"""<tr>
  <td>{p['ts_code']}</td>
  <td class="score-high"><span class="badge {score_badge}">{p['score']}</span></td>
  <td>{p['trend']}</td>
  <td>{p['mom']}<span style="color:#888;font-size:11px">({mom_detail})</span></td>
  <td>{p['vol_s']}</td>
  <td>{p['pos']}</td>
  <td>{p['close']}</td>
  <td>{p['ma5']}</td><td>{p['ma10']}</td><td>{p['ma20']}</td>
  <td>{p['adr']}</td><td>{p['vcp5']}</td>
  <td>{p['vol_ratio']}</td><td>{p['pct_ma20']}%</td>
</tr>
"""

    html += """
</table>
<div class="legend">
  <strong>VCP1.1 白皮书公式（无硬编码）</strong><br>
  <span>trend=40: close>MA5>MA10>MA20 | trend=20: close>MA20 | trend=0: else</span><br>
  <span>mom: ADR>3%=15 + vcp5<5%=15（满分30）</span><br>
  <span>vol: 量比>1.2=20, >1=10 | pos: 5%<距MA20<20%=10, 0%<距MA20<30%=5</span><br>
  <span>数据源: tushare replay daily API | 每日 20 并发拉取全市场历史 OHLCV</span>
</div>
</body></html>"""

    out = r'D:\stock_report_system\vcp11_report_{}.html'.format(trade_date)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    print(f"HTML 报告已生成: {out}")

if __name__ == '__main__':
    generate()
