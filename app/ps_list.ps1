Get-Process | Where-Object { $_.ProcessName -match 'Live|Ableton|loop|MIDI|synth|sound|hand|python|pythonw' } | Select-Object Id, ProcessName, MainWindowTitle | Format-Table -AutoSize
