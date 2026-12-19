$d = 'C:\Users\west\AppData\Local\HandFollow'
Write-Output '===== 运行日志 tail 40 ====='
Get-Content "$d\运行日志.txt" -Tail 40
Write-Output ''
Write-Output '===== 运行日志 Live/工程/错误 检索 ====='
Get-Content "$d\运行日志.txt" | Select-String -Pattern 'Live|工程|检测|error|Error|Traceback|underrun|打不开|静音|enabled' | Select-Object -Last 20
