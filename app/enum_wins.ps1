Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class E {
  public delegate bool EnumWindows(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindows cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
$target = 21984
[E]::EnumWindows({ param($h,$l)
  $pid = 0
  [E]::GetWindowThreadProcessId($h, [ref]$pid) | Out-Null
  if ($pid -eq $target) {
    $sb = New-Object System.Text.StringBuilder 256
    [E]::GetWindowText($h, $sb, 256) | Out-Null
    $r = New-Object E+RECT
    [E]::GetWindowRect($h, [ref]$r) | Out-Null
    Write-Output ("h={0} vis={1} rect=({2},{3},{4},{5}) title='{6}'" -f $h, [E]::IsWindowVisible($h), $r.Left,$r.Top,$r.Right,$r.Bottom, $sb.ToString())
  }
  return $true
}, [IntPtr]::Zero) | Out-Null
