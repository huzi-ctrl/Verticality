"""
Runs on the LAPTOP, not on a board: saves everything the ground station shows into a file, so there is a copy outside the board's own memory.
It needs Python and one package:  pip install pyserial

    python laptop_log.py            finds the board by itself
    python laptop_log.py COM5       or say which port it is on

The file is called ground_<date>_<time>.csv. Every line is saved the moment it arrives. If the cable falls out, plug it in again: the same file goes on.
What came in meanwhile is in the board's own two copies. If the disk is full, it says so, keeps everything in memory and saves it once there is room.
Type f and Enter to make the ground station look for the slow beacon, c and Enter to count the next 50 packets, or g and Enter for the last GO or NO GO before loading, just as in Thonny. Close Thonny first, only one program can use the port. Ctrl-C ends it.
"""
import sys
import threading
import time


def find_port():
    from serial.tools import list_ports
    boards = [p.device for p in list_ports.comports() if p.vid == 0x2E8A]        # Raspberry Pi's number, which MicroPython boards use
    return boards[0] if boards else None


class Keeper:
    """the file. A line that can't be saved waits until the next one can"""

    def __init__(self, out, show=print):
        self.out, self.show, self.wait, self.stuck = out, show, [], False

    def save(self, line):
        self.wait.append(line + "\n")
        try:
            self.out.write("".join(self.wait))
            self.out.flush()
        except (OSError, ValueError) as e:
            if not self.stuck:
                self.show("# THIS LAPTOP CAN'T SAVE (%s). Make room on the disk. Nothing is lost as long as this window stays open" % e)
            self.stuck = True
            return
        if self.stuck:
            self.show("# saving again, with the %d lines that had to wait" % len(self.wait))
        self.wait, self.stuck = [], False


def copy_lines(port, keeper, show=print, clock=time.strftime):
    """reads lines from an open port until it fails. Lines with numbers are saved as they are, with the laptop's time at the end"""
    while True:
        raw = port.readline()
        if not raw:
            continue
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        show(line)
        keeper.save(line + (",laptop_time" if line.startswith("pkt_num") else "" if line.startswith("#") else "," + clock("%H:%M:%S")))


def main():
    import serial
    name = time.strftime("ground_%Y-%m-%d_%H%M%S.csv")
    holder = {}

    def typed():
        for text in sys.stdin:
            if "port" in holder:
                holder["port"].write(text.encode())

    threading.Thread(target=typed, daemon=True).start()
    with open(name, "a", encoding="utf-8", newline="\n") as out:
        keeper = Keeper(out)
        print("saving to", name)
        while True:
            where = sys.argv[1] if len(sys.argv) > 1 else find_port()
            try:
                if where is None:
                    raise OSError("no board found")
                with serial.Serial(where, 115200, timeout=1) as port:
                    print("listening on", where)
                    holder["port"] = port
                    port.write(b"\x04")                 # starts the board's program if it is waiting at the prompt
                    copy_lines(port, keeper)
            except (OSError, serial.SerialException) as e:
                holder.pop("port", None)
                print("#", e, "- trying again")
                time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
