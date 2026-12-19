Get-Process python,pythonw -ErrorAction SilentlyContinue |
  Where-Object { $_.MainWindowTitle -like '*HAND FOLLOW*' } |
  Stop-Process -Force
Start-Sleep -Seconds 2
& 'C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app\launch.ps1'
