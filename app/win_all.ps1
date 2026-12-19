Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class W2 {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc e, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
  public struct RECT { public int Left, Top, Right, Bottom; }
  public static List<IntPtr> Match(uint target) {
    var res = new List<IntPtr>();
    EnumWindows((h,l)=>{ uint pid; GetWindowThreadProcessId(h,out pid); if(pid==target) res.Add(h); return true; }, IntPtr.Zero);
    return res;
  }
}
"@
$proc = Get-Process -Id 3896 -ErrorAction SilentlyContinue
if (-not $proc) { Write-Output "NO PROC"; exit }
$pid2 = [uint32]$proc.Id
$i = 0
foreach ($h in [W2]::Match($pid2)) {
  $len = [W2]::GetWindowTextLength($h)
  $sb = New-Object System.Text.StringBuilder ($len+1)
  [W2]::GetWindowText($h, $sb, $sb.Capacity) | Out-Null
  $vis = [W2]::IsWindowVisible($h)
  $r = New-Object W2+RECT
  [W2]::GetWindowRect($h, [ref]$r) | Out-Null
  Write-Output ("[{0}] h={1} vis={2} title='{3}' rect=({4},{5},{6},{7})" -f $i,$h,$vis,$sb.ToString(),$r.Left,$r.Top,$r.Right,$r.Bottom)
  if ($vis -and ($r.Right-$r.Left) -gt 50) {
    $w=$r.Right-$r.Left; $hh=$r.Bottom-$r.Top
    $bmp=New-Object System.Drawing.Bitmap $w,$hh
    $g=[System.Drawing.Graphics]::FromImage($bmp)
    $hdc=$g.GetHdc(); [W2]::PrintWindow($h,$hdc,3)|Out-Null; $g.ReleaseHdc($hdc); $g.Dispose()
    $out="C:\Users\west\Documents\ChatGPT\poster\handfollow_sound\app\win_$i.png"
    $bmp.Save($out,[System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    Write-Output "   saved $out"
  }
  $i++
}
