# 启动dashboard的PowerShell脚本
Set-Location "D:\stock_report_system\dashboard"
$pythonPath = "C:\Users\pengyuewei\AppData\Local\Programs\Python\Python313\python.exe"
Start-Process $pythonPath -ArgumentList "dashboard.py" -WindowStyle Hidden
Write-Host "Dashboard已启动，访问: http://localhost:5000"
Start-Sleep 2
# Start-Process "http://localhost:5000"
