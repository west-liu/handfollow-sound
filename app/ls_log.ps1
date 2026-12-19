$d = 'C:\Users\west\AppData\Local\HandFollow'
Get-ChildItem $d | Select-Object Name, Length, LastWriteTime | Format-Table -AutoSize
