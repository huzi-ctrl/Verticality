"""The checksums of the flight code, so that test 11 can tell whether the right files are on the board.

python manifest.py            writes ../manifest.txt. Do that after every change to the flight code that has passed the tests, then run bringup/stamp.py
python manifest.py check      says whether the files are still the ones in the list
"""
import hashlib, io, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); FW = os.path.join(HERE, '..'); LIST = os.path.join(FW, 'manifest.txt')
FILES = ('main.py', 'parts.py', 'sensors.py', 'sx1278.py', 'settings.py')
YOURS = (b'LORA_CHANNEL =', b'SERVO_OUT_DEG =', b'SERVO_DIR =', b'HEATER_OHMS =', b'BATTERY_SCALE =', b'NTC_A_LAG_C =', b'AIR_WARM_C =')          # everybody fills these in, so they don't count


def seal(name, folder=FW):
    """first 16 digits of sha256, without carriage returns, and without the lines that everybody changes"""
    t = open(os.path.join(folder, name), 'rb').read().replace(b'\r', b'')
    if name == 'settings.py': t = b'\n'.join(q for q in t.split(b'\n') if not q.startswith(YOURS))
    return hashlib.sha256(t).hexdigest()[:16]


if __name__ == '__main__':
    now = ''.join('%s  %s\n' % (seal(n), n) for n in FILES)
    if sys.argv[1:] == ['check']: ok = os.path.exists(LIST) and open(LIST, encoding='utf-8').read().replace('\r', '') == now; print('the files are the ones in the list' if ok else 'CHANGED since the list was made'); sys.exit(0 if ok else 1)
    io.open(LIST, 'w', encoding='utf-8', newline='\n').write(now); print(now, end='')
