"""
Runs on the PC, not on the board. Writes the checksums of the known flight code into tests 9, 9b and 11, so that they notice a wrong, old or changed file.

    python stamp.py            after every change of the flight code, once RevE/firmware/manifest.txt is new
    python stamp.py --check    only looks whether everything fits together

manifest.txt has one line for each file: the first 16 hex digits of its SHA-256, two spaces, its name. Carriage returns don't count, and in settings.py
the lines that are different for every can (channel, servo, heater, corrections) don't count either.
"""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLIGHT = os.path.dirname(HERE)
FILES = ("main.py", "parts.py", "sensors.py", "settings.py", "sx1278.py")
TESTS = ("test_9_flight.py", "test_9b_watchdog_knock.py", "test_11_launch_day.py")


def text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def checksum(path):
    own = tuple(p.encode() for p in re.findall(r'"([^"]+)"', re.search(r"^PERSONAL = \((.*?)\)", text(os.path.join(HERE, "bench.py")), re.M).group(1)))
    with open(path, "rb") as f:
        data = b"".join(line for line in f if os.path.basename(path) != "settings.py" or not line.startswith(own))
    return hashlib.sha256(data.replace(b"\r", b"")).hexdigest()[:16]


def main():
    wrong = []
    manifest = {}
    for line in text(os.path.join(FLIGHT, "manifest.txt")).splitlines():
        m = re.match(r"([0-9a-f]{16})  (\S+)$", line)
        if m:
            manifest[m.group(2)] = m.group(1)
    for name in FILES:
        real = checksum(os.path.join(FLIGHT, name))
        if manifest.get(name) != real:
            wrong.append("%s is %s, but manifest.txt says %s" % (name, real, manifest.get(name)))
    known = {name: manifest.get(name) for name in FILES}
    limits = re.search(r"^HEATER_OHMS_MIN, HEATER_OHMS_MAX = ([\d.]+), ([\d.]+)", text(os.path.join(FLIGHT, "settings.py")), re.M)
    limits = limits and tuple(float(v) for v in limits.groups())
    ours = tuple(float(v) for v in re.search(r"^OHMS_LOW, OHMS_HIGH = ([\d.]+), ([\d.]+)", text(os.path.join(HERE, "bench.py")), re.M).groups())
    if limits != ours:
        wrong.append("heater range: settings.py says %s, bench.py %s" % (limits, ours))
    line = "KNOWN = {%s}" % ", ".join('"%s": "%s"' % (n, known[n]) for n in FILES)
    for name in TESTS:
        path = os.path.join(HERE, name)
        old = text(path)
        new = re.sub(r"^KNOWN = \{.*?\}", line, old, count=1, flags=re.M)
        if new != old and not wrong:
            if "--check" in sys.argv:
                wrong.append(name + " has an old list. Run stamp.py")
            else:
                with open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(new)
                print("wrote the list into", name)
    if wrong:
        sys.exit("NOT all right:\n  " + "\n  ".join(wrong))
    print("all right:", ", ".join("%s %s" % (n, known[n][:8]) for n in FILES))


if __name__ == "__main__":
    main()
