"""Build the delivery folder + zip, and verify every file re-opens."""
import os, json, csv, shutil, glob, zipfile, math as m
import cadquery as cq, trimesh
from params import *
import assembly as A, audit as AU, bought as bo

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'out')
PKG = os.path.join(HERE, '..', 'Verticality_CAD_Rev%s' % REV)
if os.path.exists(PKG): shutil.rmtree(PKG)
for d in ('step', 'stl', 'assembly', 'src', 'renders', 'audit'):
    os.makedirs(os.path.join(PKG, d))
R = json.load(open(os.path.join(OUT, 'audit', 'audit.json'), encoding='utf-8'))
LAYER = {'VT-09': 0.12, 'VT-06': 0.15, 'VT-07': 0.15, 'VT-04': 0.15, 'VT-04M': 0.15, 'VT-05': 0.2}
SUPPORT = {'VT-08': 'tree supports under the band only (keep them off the teeth)'}
ORIENT_TXT = {'upright': 'as installed (bottom face down)', 'flip': 'upside down (top face on the bed)', 'leg': 'on its side, tongue face down',
              'hub': 'standing, D-stub up', 'hubm': 'standing, D-stub up', 'foot': 'socket end down, spikes up', 'spring': 'flat',
              'finger': 'beam face down (tooth up)', 'pinion': 'hub end down (horn pocket on the bed)'}
rows = []
problems = []
for pid, d in A.PRINTED.items():
    s = A.part(pid)
    fname = pid.replace(' ', '_').replace('.', 'p')
    for ext in ('step', 'stl'):
        shutil.copy(os.path.join(OUT, ext, fname + '.' + ext), os.path.join(PKG, ext, fname + '.' + ext))
    # verify: STEP re-import matches volume, STL is watertight
    st = cq.importers.importStep(os.path.join(PKG, 'step', fname + '.step')).val()
    dv = abs(st.Volume() - s.Volume())
    msh = trimesh.load(os.path.join(PKG, 'stl', fname + '.stl'))
    if dv > 0.01 * s.Volume() or not st.isValid() or not msh.is_watertight:
        problems.append((pid, dv, st.isValid(), msh.is_watertight))
    g_each = AU.printed_mass(pid, s)
    pr = next(r for r in R['print'] if r['id'] == pid)
    key = pid.split()[0]
    rows.append({'ID': key, 'Part': ' '.join(pid.split()[1:]), 'Qty': d['qty'], 'Material': d['mat'], 'Colour': d.get('colour', 'any'),
                 'Print orientation': ORIENT_TXT[d['orient']], 'Layer (mm)': LAYER.get(key, 0.2),
                 'Walls / infill': d['walls'] if d['infill'] >= 100 or '%' in d['walls'] else '%s, %d%% infill' % (d['walls'], d['infill']),
                 'Supports': SUPPORT.get(key, 'none'), 'Bed footprint x height (mm)': '%.0f x %.0f x %.0f' % tuple(pr['bed']),
                 'Mass each (g)': round(g_each, 1), 'STEP': 'step/%s.step' % fname, 'STL': 'stl/%s.stl' % fname})
with open(os.path.join(PKG, 'parts_list.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

# BOM-reconciled hardware / bought list
rod_len = (CAP_Z[2] - 0.2) - (LB_Z[0] - NYLOC['h'])
hw = [
    ('M3 A2 threaded rod (cut from 2x 300 mm pack, Amazon UK)', 3, '%.1f mm long, deburr ends' % rod_len, 'BOM row 33 (Amazon UK)'),
    ('M3 A2 stainless nyloc nuts + flat washers', 7, '3 under lower bulkhead, 3 in cap counterbores, 1 + washer under the eyebolt floor', 'BOM row 40 (School Lab Stock)'),
    ('M3 x 8 countersunk screws, ISO 10642 / DIN 7991, steel (A2 or 8.8)', 6, 'Rev D shell joints: 3 cap->shell at Z104, 3 shell->base at Z6; heads sit flush inside D64; bring 4 spares', 'NEW - BOM row 40 (School / Lab Stock, or any ~3 GBP pack)'),
    ('M3 hex nuts, ISO 4032 (2.4 mm thick)', 6, 'captive in the cap nut traps (push in from inside) and the base slots (drop in from the top); bring 4 spares', 'NEW - BOM row 40 (School / Lab Stock)'),
    ('M3 A2 stainless lifting eye bolt', 1, 'collar straight on the 5 mm cap floor, washer + nyloc underneath; shank cut to %.1f mm below the collar (tip at Z%.1f, 1 mm over U1). Shank shorter than %.1f mm: use a plain M3 nut + thread-locker instead of the nyloc' % (EYE['shank_l'], EYE['pocket_floor'] - EYE['shank_l'], EYE['shank_l']), 'BOM row 34 (eBay UK 323003622859)'),
    ('1.75 mm %s filament cross-pins' % MAT_MAIN, 3, 'foot cross-pins only, cut flush (~3.4 mm). The shell joints are steel screws since Rev D', 'BOM row 39 (School %s filament)' % MAT_MAIN),
    ('Fluorescent %s filament (orange, pink or yellow)' % MAT_MAIN, 1, 'shell, base, legs, feet and cap: Launch Access ask for bright un-natural colours, never black or green. No spool? Wrap the shell in fluorescent vinyl tape (D64.2 still fits)', 'BOM row 39 (School filament stock)'),
    ('Parachute: ripstop canopy about 33 cm + 8 shroud lines + barrel swivel', 1, 'cut the canopy so descent is >= 10 m/s: 33 cm is about 10 m/s by the PDR drag estimate (38 cm gives only 8.7); measure, and trim towards 30 cm if slower than 10. Legs are designed for 10 m/s, so stay near 10-12; 8 lines of kite line or thin braided nylon, NOT paracord or fishing line; swivel or screw-gate link on the eyebolt, never a keyring', 'BOM rows 31, 32, 41'),
    ('Scrap steel ballast + epoxy', 1, 'about %.0f g, potted flush in the base underside pocket (weigh build first)' % R['mass']['ballast_used_g'], 'BOM row 42 (School Workshop Stock)'),
    ('TowerPro MG90S 180-deg metal-gear servo + 2 screws + horn', 1, 'cut single-arm horn to 9 x 5 stub; 88.0 deg travel LOCK->RELEASE', 'BOM row 30 (eBay UK 188944133546)'),
    ('103450 3.7V 2000mAh protected LiPo cell (JST-PH 2.0)', 1, 'check polarity & fit inside 34.8 x 50.8 mm shell reliefs', 'BOM row 28 (AliExpress 1005002919536938)'),
    ('SOFNG SS-12D00-G3 SPDT slide switch (LCSC C22355741)', 1, '8.8x3.9x4.2 mm body, 3.0 mm knob recessed at 180 deg, drop of CA', 'BOM row 23 (LCSC C22355741)'),
    ('Yageo MFR2WSJT-73-15R 15 Ohm 2W axial heater (LCSC C176558)', 1, 'D4.5 x 11.5 mm in Chamber A bore with thermal paste', 'BOM row 24 (LCSC C176558)'),
    ('BAT Wireless BW433SNX21-5W2 433MHz spring antenna + U.FL pigtail', 1, 'D5.0 x 21.0 mm coil in cap saddle + U.FL coax to Ra-02 (U5)', 'BOM rows 22 & 36 (LCSC C496554 + eBay)'),
    ('Adafruit ADXL375 +-200g breakout + GY-BMP280-3.3 barometer', 1, 'ADXL375 in VT-13 pocket; BMP280 inverted (inward overhang) on U6', 'BOM rows 25 & 26 (eBay UK)'),
    ('TSL2591 light sensor modules (x2) + 10k NTC thermistors (x2)', 2, '19x16x1 mm TSL modules + thin-film NTCs in Chambers A & B', 'BOM rows 27 & 35 (eBay UK + AliExpress)'),
    ('1.5 / 2.0 mL screw-cap sterile sample vials (D10.8 x 40 mm)', 2, 'Pyrocystis culture in Chamber A (heated) & Chamber B (control)', 'BOM rows 37-39 (Darwin Bio + School Lab)'),
    ('JST-PH 2-wire battery lead / extension (~110 mm)', 1, 'routes battery up 120/240 deg riser to J1 (LCSC C131337)', 'Make from Lab Stock wire + JST-PH'),
    ('Black RTV silicone / light-tight putty + thermal paste + 0.5mm EVA foam', 1, 'seal wire channels & TSL pockets light-tight; paste on R8; thin pad over LiPo', 'School Lab / Prep Room consumables'),
]
with open(os.path.join(PKG, 'hardware_list.csv'), 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['Item', 'Qty', 'Notes', 'Source']); w.writerows(hw)

# assemblies, source, renders, audit
for p in glob.glob(os.path.join(OUT, 'assembly', '*.step')):
    shutil.copy(p, os.path.join(PKG, 'assembly'))
for p in glob.glob(os.path.join(HERE, '*.py')):
    if os.path.basename(p) not in ('thin.py', 'gapcheck.py'):
        shutil.copy(p, os.path.join(PKG, 'src'))
for p in ['flight_and_deployed', 'ext_flight_0', 'joints_sheet', 'asm_flight_0', 'asm_flight_1', 'asm_deployed_0', 'asm_deployed_1', 'sec_flight_0', 'sec_deployed_0', 'explode_0', 'parts_sheet']:
    rp = os.path.join(OUT, 'render', p + '.png')
    if os.path.exists(rp):
        shutil.copy(rp, os.path.join(PKG, 'renders'))
shutil.copy(os.path.join(OUT, 'audit', 'audit.json'), os.path.join(PKG, 'audit'))
if os.path.exists(os.path.join(OUT, 'audit', 'audit_log.txt')):
    shutil.copy(os.path.join(OUT, 'audit', 'audit_log.txt'), os.path.join(PKG, 'audit'))
import readme
print('readme', readme.write_readme(PKG, R))
print('problems', problems)
print('parts', len(rows), 'rod length', round(rod_len, 1))
for r in rows: print(r['ID'], r['Qty'], r['Mass each (g)'], r['Print orientation'])
