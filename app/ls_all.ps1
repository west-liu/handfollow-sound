$d = 'C:\Users\west\AppData\Local\HandFollow'
Get-ChildItem $d -Recurse -File -Include *.json | Select-Object FullName, Length, LastWriteTime | Format-Table -AutoSize
Write-Output '===== 各 json 内容 ====='
Get-ChildItem $d -Recurse -File -Include *.json | ForEach-Object { Write-Output ('--- ' + $_.FullName); Get-Content $_.FullName }
