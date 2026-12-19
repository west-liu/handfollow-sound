$d = 'C:\Users\west\AppData\Local\HandFollow'
Get-Content "$d\连接日志.txt" | Select-String -Pattern 'MIDI OPEN' | Select-Object -Last 10
