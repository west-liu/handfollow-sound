$rt = 'C:\Users\west\AppData\Local\Programs\HandFollow\1.5.2\runtime\python.exe'
$app = 'C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app'
& $rt -m py_compile "$app\audio.py" "$app\main.py"
if ($LASTEXITCODE -eq 0) { Write-Output 'COMPILE OK' } else { Write-Output 'COMPILE FAIL' }
