$d = 'C:\Users\west\AppData\Local\HandFollow'
Write-Output '===== 连接日志 tail 50 ====='
Get-Content "$d\连接日志.txt" -Tail 50
Write-Output ''
Write-Output '===== vj_log ====='
Get-Content "$d\vj_log.txt" -Tail 30
Write-Output ''
Write-Output '===== 音频设置 ====='
Get-Content "$d\音频设置.json"
Write-Output ''
Write-Output '===== 模型设置 ====='
Get-Content "$d\模型设置.json"
