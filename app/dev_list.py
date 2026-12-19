import sounddevice as sd
for i, m in enumerate(sd.query_devices()):
    print(i, '|', m['name'], '| out', m['max_output_channels'], '| in', m['max_input_channels'])
print('default', sd.default.device)
