// The real MicroPython 1.29 for the RP2040 on an emulated chip (rp2040js), with pretend parts on the CanSat board's own pins.
// It needs three downloads in this folder: the emulator (npm pack rp2040js, then unpack it, which gives "package"), the chip's boot program
// (demo/bootrom.ts from github.com/wokwi/rp2040js) and MicroPython for the Pico from micropython.org, saved as pico.uf2.
//   node board.mjs install ../.. flash.bin          puts main.py, parts.py, settings.py, sensors.py, sx1278.py and servo_cal.py on the board, as Thonny would. HEATER_OHMS is set to 30
//   node board.mjs install ../.. flash_full.bin full    the same, and then fills its memory up
//   node board.mjs install ../.. flash_flew.bin flew    the same, with the last flight not cleared
//   node board.mjs ground ../.. flash_ground.bin        the ground station's board, see find.mjs
//   node fly.mjs flash.bin normal                                  switches it on and flies it, see fly.mjs
import fs from 'fs';
const here = new URL('.', import.meta.url), D = new URL('package/dist/esm/', here).href, near = f => new URL(f, here);
const { RP2040, USBCDC, GPIOPinState } = await import(D + 'index.js'); const { SimulationClock } = await import(D + 'clock/simulation-clock.js');
const HIGH = GPIOPinState.High, LOW = GPIOPinState.Low;
const rom = new Uint32Array(fs.readFileSync(near('bootrom.ts'), 'utf8').split('[')[1].match(/0x[0-9a-f]+/gi).map(Number));
const rom16 = a => (rom[a >> 2] >>> ((a & 2) * 8)) & 0xffff;
const romFn = {}; for (let t = rom16(0x14); rom16(t); t += 4) romFn[String.fromCharCode(rom16(t) & 255, rom16(t) >> 8)] = rom16(t + 2) & ~1;

export class Board {
  constructor(flash, parts, t0 = 0) {
    this.clock = new SimulationClock(); this.t0 = t0; const m = this.m = new RP2040(this.clock); this.parts = parts; this.out = ''; this.uart = ''; this.servo = []; this.heat = []; this.again = null; this.flashMs = 0;
    m.loadBootrom(rom); m.logger = { debug() {}, info() {}, warn() {}, error: (n, t) => { this.err = (this.err || 0) + 1; if (this.err < 4) console.error('emulator:', n, t); } };
    if (flash.subarray(0, 4).toString() === 'UF2\n') { m.flash.fill(0xff); for (let i = 0; i < flash.length; i += 512) m.flash.set(flash.subarray(i + 32, i + 32 + flash.readUInt32LE(i + 16)), flash.readUInt32LE(i + 12) - 0x10000000); } else m.flash.set(flash);
    const spi = (i, chips) => { m.spi[i].onTransmit = v => { const c = chips.find(c => m.gpio[c.cs].value === LOW); this.clock.createAlarm(() => m.spi[i].completeTransmit(c && parts[c.name] ? parts[c.name].byte(v, this.now()) & 255 : 0)).schedule(8e9 / Math.max(1e5, m.spi[i].clockFrequency)); }; chips.forEach(c => m.gpio[c.cs].addListener(s => { if (s === LOW) parts[c.name]?.select(this.now()); else parts[c.name]?.release?.(this.now()); })); };
    spi(1, [{ cs: 11, name: 'bmp' }, { cs: 13, name: 'acc' }]); spi(0, [{ cs: 17, name: 'radio' }]);
    for (const i of [0, 1]) { const b = m.i2c[i], c = () => parts['lux' + i]; let first = true, ptr = 0; const later = f => this.clock.createAlarm(f).schedule(22500);
      b.onConnect = (a, mode) => later(() => { first = mode === 0; b.completeConnect(a === 0x29 && !!c()?.alive(this.now())); }); b.onWriteByte = v => later(() => { if (first) { ptr = v & 31; first = false; } else c().write(ptr++, v); b.completeWrite(true); }); b.onReadByte = () => later(() => b.completeRead(c().read(ptr++, this.now()))); }
    m.adc.onADCRead = ch => this.clock.createAlarm(() => m.adc.completeADCRead(ch < 3 ? parts.adc(ch, this.now()) >> 4 : 876, false)).schedule(2000);
    // the emulator's serial port fires its 'ready for more' interrupt for ever. The real one (PL011, RP2040 datasheet 4.2) has a 32 place buffer and fires once, when that runs down to half
    const u = m.uart[0], line = [], put = u.writeUint32.bind(u); u.checkInterrupts = () => m.setInterrupt(u.irq, !!(u.interruptStatus & u.interruptMask)); Object.defineProperty(u, 'flags', { get: () => (u.rxFIFO.empty ? 0x10 : 0) | (line.length >= 32 ? 0x20 : 0) | (line.length ? 0x08 : 0x80) });
    const shift = () => { this.uart += String.fromCharCode(line.shift()); if (line.length === 16) { u.interruptStatus |= 0x20; u.checkInterrupts(); } if (line.length) this.clock.createAlarm(shift).schedule(1e10 / u.baudRate); };
    u.writeUint32 = (o, v) => { if (o) return put(o, v); if (line.length < 32) line.push(v & 255); else this.lost = (this.lost || 0) + 1; if (line.length === 1) this.clock.createAlarm(shift).schedule(1e10 / u.baudRate); };
    const reset = () => { this.again = 'reset'; throw 'reset'; }; m.peripherals[0x40058].onWatchdogTrigger = reset;
    this.cdc = new USBCDC(m.usbCtrl); this.cdc.onSerialData = v => { this.out += Buffer.from(v).toString('latin1'); }; this.cdc.onDeviceConnected = () => { this.usb = true; };
    const int1 = () => { const q = parts.acc; if (q?.int1) m.gpio[22].setInputValue(q.int1(this.now())); this.clock.createAlarm(int1).schedule(q?.near?.(this.now()) ? 2e5 : 5e6); }; int1();      // the accelerometer's knock pin
    this.leak = 0; const watch = () => { const wired = m.gpio[10].functionSelect === 4; if (wired && m.gpio[9].value !== HIGH) this.leak += 5; const pulse = wired && m.gpio[9].value === HIGH ? (m.pwm.channels[5].readRegister(0xc) & 0xffff) / (m.pwm.channels[5].readRegister(0x10) + 1) * 20000 : 0, h = m.gpio[8].functionSelect === 4 ? (m.pwm.channels[4].readRegister(0xc) & 0xffff) / (m.pwm.channels[4].readRegister(0x10) + 1) * 100 : 0;
      const a = pulse > 300 ? Math.round((pulse - 500) / 2000 * 1800) / 10 : null, s = this.servo.at(-1); if (a !== (s ? s[1] : null)) this.servo.push([this.now(), a]); if (!this.heat.length || Math.abs(this.heat.at(-1)[1] - h) > .5) this.heat.push([this.now(), h]); this.clock.createAlarm(watch).schedule(5e6); }; watch();
    this.hook = { [romFn.RE]: () => { const [a, n] = m.core.registers; m.flash.fill(0xff, a, a + n); return n / 4096 * 45; }, [romFn.RP]: () => { const [a, p, n] = m.core.registers; for (let i = 0; i < n; i++) m.flash[a + i] &= m.readUint8(p + i); this.saved?.push([this.now() + n / 256 * .7, Buffer.from(m.flash.subarray(a, a + n))]); return n / 256 * .7; } };      // the chip's own flash routines, with the W25Q128's typical times
    m.core.PC = 0x10000000;
  }
  now() { return this.t0 + this.clock.nanos / 1e6; }
  run(until, stop = () => false) {
    const { m, clock } = this, core = m.core; let n = 0;
    try { while (!this.again) {
      if ((++n & 1023) === 0 && (this.now() >= until || stop())) return;
      if (core.waiting) { clock.tick(Math.max(8, clock.nanosToNextAlarm)); if (this.now() >= until) return; continue; }
      const pc = core.PC; if (pc < 0x4000 && this.hook[pc]) { const ms = this.hook[pc](); this.flashMs += ms; core.PC = core.LR & ~1; clock.tick(ms * 1e6); continue; }
      clock.tick(core.executeInstruction() * 8);
    } } catch (e) { if (e !== 'reset') throw e; }
  }
  send(text) { for (const c of Buffer.from(text, 'latin1')) { while (this.cdc.txFIFO.full) this.run(this.now() + 1); this.cdc.sendSerialByte(c); } }
  raw(code) {      // one command through the raw prompt, as Thonny and mpremote do
    this.out = ''; this.send(code + '\x04'); this.run(this.now() + 60000, () => this.out.split('\x04').length > 2); const [o, e] = this.out.split('OK').slice(1).join('OK').split('\x04'); if (e) throw Error(e); return o;
  }
  prompt() {      // Ctrl-C until the prompt answers, as Thonny does
    this.run(this.now() + 8000, () => this.usb); this.out = ''; for (let i = 0; i < 40 && !this.out.includes('>>> '); i++) { this.send('\x03'); this.run(this.now() + 100); } this.send('\r'); this.run(this.now() + 100); this.out = ''; this.send('\x01'); this.run(this.now() + 3000, () => this.out.includes('raw REPL')); if (!this.out.includes('raw REPL')) throw Error('no prompt: ' + this.out); this.run(this.now() + 20); }
}

if (process.argv[1].endsWith('board.mjs') && ['install', 'ground'].includes(process.argv[2])) {
  const files = process.argv[2] === 'ground' ? { 'settings.py': 'settings.py', 'sx1278.py': 'sx1278.py', 'main.py': 'ground_station.py' } : { 'settings.py': 'settings.py', 'sensors.py': 'sensors.py', 'sx1278.py': 'sx1278.py', 'parts.py': 'parts.py', 'servo_cal.py': 'servo_cal.py', 'main.py': 'main.py' };
  const dir = process.argv[3], b = new Board(fs.readFileSync(near('pico.uf2')), { adc: () => 0 }); b.prompt(); console.log(b.raw('import sys;print(sys.implementation, sys.version)').trim());
  for (const [f, from] of Object.entries(files)) { let s = fs.readFileSync(dir + '/' + from); if (f === 'settings.py') s = Buffer.from(s.toString().replace(/^HEATER_OHMS = 0\.0 /m, 'HEATER_OHMS = 30.')); b.raw(`f=open('${f}','wb');w=f.write`); for (let i = 0; i < s.length; i += 240) b.raw('w(bytes.fromhex("' + s.subarray(i, i + 240).toString('hex') + '"))'); b.raw('f.close()'); }
  console.log(b.raw('import os;print([(f,os.stat(f)[6]) for f in os.listdir()],os.statvfs("/")[:4])').trim()); if (process.argv[5] === 'flew') b.raw('f=open("flew","w");w=f.write("L 99000 0 0 0");f.close()'); if (process.argv[5] === 'full') console.log(b.raw('import os\nf=open("filler","wb")\nb=bytes(4096)\nfor i in range(os.statvfs("/")[3]-5): f.write(b)\nf.close();print("4 KB blocks still free:",os.statvfs("/")[3])').trim()); fs.writeFileSync(process.argv[4], b.m.flash.subarray(0, 2 << 20)); console.log('flash saved after', Math.round(b.now()), 'ms of board time');
}
