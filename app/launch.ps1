$app = 'C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app'
$rt  = 'C:\Users\west\AppData\Local\Programs\HandFollow\1.5.2\runtime\python.exe'
$out = Join-Path $app 'launch.out.log'
$err = Join-Path $app 'launch.err.log'
foreach ($f in @($out,$err)) { if (Test-Path $f) { Remove-Item $f -Force } }
$p = Start-Process -FilePath $rt -ArgumentList "`"$app\main.py`"" `
  -WorkingDirectory $app -RedirectStandardOutput $out -RedirectStandardError $err `
  -PassThru -WindowStyle Normal
Start-Sleep -Seconds 6
Write-Output ("PID=" + $p.Id)
Write-Output '--- stderr ---'
if (Test-Path $err) { Get-Content $err -Tail 15 }
Write-Output '--- stdout ---'
if (Test-Path $out) { Get-Content $out -Tail 15 }
