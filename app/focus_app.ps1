Add-Type @"
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
"@
$p = Get-Process -Id 3896 -ErrorAction SilentlyContinue
if ($p) {
  foreach ($h in $p.MainWindowHandle) {
    if ($h -ne [IntPtr]::Zero) {
      [W]::ShowWindow($h, 9) | Out-Null
      [W]::ShowWindow($h, 3) | Out-Null
      [W]::SetForegroundWindow($h) | Out-Null
      Write-Output ("handle=" + $h)
    }
  }
  Write-Output ("title=" + $p.MainWindowTitle)
} else {
  Write-Output "NOT RUNNING"
}
