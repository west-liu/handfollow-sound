import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from midiout import list_ports
for i, n in enumerate(list_ports()):
    print(i, '·', n)
