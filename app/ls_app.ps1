$a = 'C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app'
Get-ChildItem $a -File | Where-Object { $_.Name -match 'log|err|out|txt|wav' } | Select-Object Name, Length, LastWriteTime | Format-Table -AutoSize
