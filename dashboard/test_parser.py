import re
import os
import sys

# Force utf-8 for stdout
sys.stdout.reconfigure(encoding='utf-8')

CONFIG = {
    'STATE_MACHINE_FILE': 'test_state_machine.md'
}

def parse_state_machine_md():
    """解析持仓状态机MD文件 (Source of Truth)"""
    path = CONFIG['STATE_MACHINE_FILE']
    if not os.path.exists(path):
        return []
    
    positions = []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            
        # 寻找核心看板表格
        table_start = -1
        for i, line in enumerate(lines):
            if '| 股票名称 | 代码 |' in line:
                table_start = i + 2
                break
        
        if table_start == -1: return []
        
        for i in range(table_start, len(lines)):
            line = lines[i].strip()
            if not line.startswith('|'): break
            
            parts = [p.strip() for p in line.split('|')]
            if len(parts) < 10: continue
            
            # | 名称 | 代码 | 入场价 | 现价 | 收益率 | 最高收益 | 止盈位 | 状态 | 决策建议 |
            # 零件: [0, 名称, 代码, 入场价, 现价, 收益率, 最高收益, 止盈位, 状态, 决策建议, 11]
            positions.append({
                'name': parts[1],
                'code': parts[2],
                'entry_price': float(parts[3]) if parts[3] != '--' else 0,
                'max_price': 0, # 由行情接口补充
                'stop_loss': 0, # 由策略逻辑补充
                'entry_date': '', # 由详细日志补充
                'status': parts[8],
                'advice': parts[9]
            })
            
        # 补充入场日期 (从详细日志)
        for p in positions:
            code = p['code']
            for i in range(len(lines)):
                if f'### [{code}]' in lines[i]:
                    for j in range(i+1, min(i+10, len(lines))):
                        if '入场日期' in lines[j]:
                            match = re.search(r'\d{4}-\d{2}-\d{2}', lines[j])
                            if match:
                                p['entry_date'] = match.group(0).replace('-', '')
                            break
                        if lines[j].startswith('---'): break
                    break
    except Exception as e:
        print(f"[ERROR] Parse state machine failed: {e}")
        
    return positions

# Test scenarios
scenarios = {
    "normal": """# 持仓状态机
| 股票名称 | 代码 | 入场价 | 现价 | 收益率 | 最高收益 | 止盈位 | 状态 | 决策建议 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 京运通 | 601908 | 4.29 | 4.50 | +4.90% | 17.25% | 4.68 | 🔴 | 建议卖出 |

### [601908] 京运通
- 入场日期: 2026-03-24
""",
    "malformed_row": """# 持仓状态机
| 股票名称 | 代码 | 入场价 | 现价 | 收益率 | 最高收益 | 止盈位 | 状态 | 决策建议 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 京运通 | 601908 | 4.29 | 4.50 | +4.90% |
""",
    "bad_numeric": """# 持仓状态机
| 股票名称 | 代码 | 入场价 | 现价 | 收益率 | 最高收益 | 止盈位 | 状态 | 决策建议 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 京运通 | 601908 | bad_price | 4.50 | +4.90% | 17.25% | 4.68 | 🔴 | 建议卖出 |
""",
    "missing_log": """# 持仓状态机
| 股票名称 | 代码 | 入场价 | 现价 | 收益率 | 最高收益 | 止盈位 | 状态 | 决策建议 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 京运通 | 601908 | 4.29 | 4.50 | +4.90% | 17.25% | 4.68 | 🔴 | 建议卖出 |
"""
}

for name, content in scenarios.items():
    with open(CONFIG['STATE_MACHINE_FILE'], 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"Testing scenario: {name}")
    results = parse_state_machine_md()
    print(f"Results: {results}\n")

if os.path.exists(CONFIG['STATE_MACHINE_FILE']):
    os.remove(CONFIG['STATE_MACHINE_FILE'])
