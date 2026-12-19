$d = 'C:\Users\west\AppData\Local\HandFollow'
Get-Content "$d\连接日志.txt" | Select-String -Pattern 'MIDI OPEN|MIDI|SCENE|scene|鼓|drums|情绪|emotion|track|TRACK|Live|工程|静音|本地' | Select-Object -Last 40
