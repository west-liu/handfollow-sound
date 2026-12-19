$cfg = 'C:\Users\west\AppData\Local\HandFollow\音频设置.json'
Copy-Item $cfg ($cfg + '.bak6') -Force
Set-Content -Path $cfg -Value '{"device": 9}' -Encoding UTF8
Get-Content $cfg
