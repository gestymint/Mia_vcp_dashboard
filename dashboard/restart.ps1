# Dashboard 重启脚本
$port = 5000
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# 关闭占用5000端口的进程
Write-Host "正在关闭占用端口 $port 的进程..." -ForegroundColor Yellow
$connections = netstat -ano | Select-String ":$port\s"
foreach ($conn in $connections) {
    $parts = $conn -split '\s+' | Where-Object { $_ -ne '' }
    if ($parts.Count -ge 5) {
        $procId = $parts[-1]
        if ($procId -and $procId -match '^\d+$') {
            try {
                Stop-Process -Id ([int]$procId) -Force -ErrorAction SilentlyContinue
                Write-Host "  已终止进程 PID: $procId" -ForegroundColor Green
            } catch {
                # 忽略错误
            }
        }
    }
}

# 等待端口释放
Start-Sleep -Seconds 2

# 启动 Dashboard
Write-Host "正在启动 Dashboard..." -ForegroundColor Green
Write-Host "访问地址: http://localhost:5000" -ForegroundColor Cyan
& "D:\stock_report_system\venv\Scripts\python.exe" "$scriptDir\dashboard.py"
