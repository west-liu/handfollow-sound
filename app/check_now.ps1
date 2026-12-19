$a = 'C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app'
$d = 'C:\Users\west\AppData\Local\HandFollow'
Write-Output '===== python 进程 ====='
Get-Process | Where-Object { $_.ProcessName -match 'python' } | Select-Object Id, ProcessName, MainWindowTitle | Format-Table -AutoSize
Write-Output '===== 音频设置 ====='
Get-Content "$d\音频设置.json"
Write-Output ''
Write-Output '===== 连接日志 tail 60 ====='
Get-Content "$d\连接日志.txt" -Tail 60
