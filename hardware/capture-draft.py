"""Build the initial KiCad child sheet from installed KiCad 9 symbols."""
import json
import re
import sys
from pathlib import Path
from uuid import uuid4


def quoted(value):
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'


def blocks(text, indent, key):
    return re.findall(rf'(?ms)^\t{{{indent}}}\({key} (?:(?!^\t{{{indent}}}\)$).)*^\t{{{indent}}}\)', text)


def symbol(library, name):
    if library == 'CN105':
        pin_rows, footprint, datasheet = custom_symbols[name]
        pin_defs = []
        for index, (number, caption, kind, side) in enumerate(pin_rows):
            x = -15.24 if side == 'left' else 15.24
            y = 5.08 - 2.54 * sum(row[3] == side for row in pin_rows[:index])
            angle = 0 if side == 'left' else 180
            pin_defs.append(f'''\t\t\t(pin {kind} line
                (at {x:g} {y:g} {angle}) (length 2.54)
                (name "{caption}" (effects (font (size 1 1))))
                (number "{number}" (effects (font (size 1 1))))
            )''')
        pins = '\n'.join(pin_defs)
        return f'''(symbol "CN105:{name}"
          (property "Reference" "U" (at 0 10.16 0) (effects (font (size 1 1))))
          (property "Value" "{name}" (at 0 7.62 0) (effects (font (size 1 1))))
          (property "Footprint" "{footprint}" (at 0 0 0) (effects (font (size 1 1)) (hide yes)))
          (property "Datasheet" "{datasheet}" (at 0 0 0) (effects (font (size 1 1)) (hide yes)))
          (symbol "{name}_0_1"
            (rectangle (start -12.7 7.62) (end 12.7 -7.62)
              (stroke (width 0.254) (type default)) (fill (type background))))
          (symbol "{name}_1_1"
{pins}
          ))'''
    if library == 'S05B-PASK-2':
        connector = next(item for item in blocks(source, 2, 'symbol')
                         if item.startswith(f'\t\t(symbol "{library}:{name}"'))
        return re.sub(r'\(pin (?:power_in|input|output) ', '(pin passive ', connector).replace('\n\t', '\n')
    library_path = libraries / f'{library}.kicad_sym'
    definition = next(item for item in blocks(library_path.read_text(encoding='utf8'), 1, 'symbol')
                      if item.startswith(f'\t(symbol "{name}"'))
    parent = re.search(r'\(extends "([^"]+)"\)', definition)
    if parent:
        base = symbol(library, parent[1])
        children = '\n'.join(blocks(base, 2, 'symbol')).replace(f'"{parent[1]}_', f'"{name}_')
        prefix = base.split('\n\t\t(property ', 1)[0]
        prefix = prefix.replace(f'{library}:{parent[1]}', f'{library}:{name}', 1)
        definition = prefix + '\n' + '\n'.join(blocks(definition, 2, 'property')) + '\n' + children + '\n\t)'
    return definition.replace(f'(symbol "{name}"', f'(symbol "{library}:{name}"', 1)


def global_label(net, x, y, angle=0):
    return (f'(global_label {quoted(net)} (shape passive) (at {x:g} {y:g} {angle:g}) '
            f'(effects (font (size 1 1)) (justify {"left" if angle else "right"})) (uuid "{uuid4()}"))')


def float_mounting_holes(schematic, symbol_library):
    mechanical = (symbol_library / 'Mechanical.kicad_sym').read_text(encoding='utf8')
    hole = next(block for block in blocks(mechanical, 1, 'symbol')
                if block.startswith('\t(symbol "MountingHole"'))
    hole = hole.replace('"MountingHole"', '"Mechanical:MountingHole"', 1)
    schematic = schematic.replace('\t(lib_symbols\n', '\t(lib_symbols\n' + hole + '\n', 1)

    def transform(match):
        component = match[0]
        if re.search(r'\(property "Reference" "#PWR02[234]"', component):
            return ''
        if re.search(r'\(property "Reference" "H[123]"', component):
            component = component.replace('MountingHole_Pad', 'MountingHole')
            component = component.replace('MountingHole_2.7mm_M2.5_Pad', 'MountingHole_2.7mm_M2.5')
            return re.sub(r'(?ms)^\t{2}\(pin "1".*?^\t{2}\)\n', '', component)
        return component

    return re.sub(r'(?ms)^\t\(symbol\n.*?^\t\)', transform, schematic)


def part(lib_id, reference, value, x, y, nets, footprint=None):
    library, name = lib_id.split(':')
    definition = definitions.setdefault(lib_id, symbol(library, name))
    fields = {}
    for key in ('Footprint', 'Datasheet', 'Description'):
        match = re.search(rf'\(property "{key}" ("(?:\\.|[^"\\])*")', definition)
        fields[key] = match[1] if match else '""'
    if footprint is not None:
        fields['Footprint'] = quoted(footprint)
    properties = [f'(property "Reference" "{reference}" (at {x} {y-5} 0) (effects (font (size 1.27 1.27))))',
                  f'(property "Value" {quoted(value)} (at {x} {y-2.5} 0) (effects (font (size 1 1))))']
    properties.extend(f'(property "{key}" {val} (at {x} {y} 0) (effects (font (size 1 1)) (hide yes)))'
                      for key, val in fields.items())
    pins = re.findall(r'(?ms)^\t{3}\(pin \S+ \S+\s+\(at ([^ ]+) ([^ ]+) (\d+)\).*?\(number "([^"]+)"', definition)
    if missing := set(nets) - {pin[3] for pin in pins}:
        raise ValueError(f'{reference} unknown pins {missing}')
    expected_nets[reference] = nets
    part_pins = []
    for px, py, angle, pin in pins:
        part_pins.append(f'(pin "{pin}" (uuid "{uuid4()}"))')
        sx, sy = round(x + float(px), 4), round(y - float(py), 4)
        net = nets.get(pin)
        if not net:
            items.append(f'(no_connect (at {sx:g} {sy:g}) (uuid "{uuid4()}"))')
            continue
        dx, dy = {0: (-5.08, 0), 180: (5.08, 0), 90: (0, 5.08), 270: (0, -5.08)}[int(angle)]
        tx, ty = sx + dx, sy + dy
        items.append(f'(wire (pts (xy {sx:g} {sy:g}) (xy {tx:g} {ty:g})) (stroke (width 0) (type default)) (uuid "{uuid4()}"))')
        items.append(global_label(net, tx, ty, 180 if dx > 0 else 0))
    items.append(f'''(symbol (lib_id "{lib_id}") (at {x} {y} 0) (unit 1)
        (in_bom yes) (on_board yes) (dnp no) (uuid "{uuid4()}")
        {' '.join(properties + part_pins)}
        (instances (project "cn105-controller" (path "/{root_id}/{sheet_id}" (reference "{reference}") (unit 1)))))''')


target = Path(sys.argv[1])
libraries = Path(sys.argv[2])
root = target / 'cn105-controller.kicad_sch'
source = root.read_text(encoding='utf8')
root_id = re.search(r'\(uuid "([^"]+)"\)', source)[1]
sheet_id = str(uuid4())
definitions = {}
items = []
expected_nets = {}
custom_symbols = {
    'TPS259620DDAR': ([
        ('4', 'IN', 'power_in', 'left'), ('3', 'EN', 'input', 'left'),
        ('2', 'dVdt', 'passive', 'left'), ('1', 'GND', 'power_in', 'left'),
        ('9', 'EP', 'passive', 'left'), ('5', 'OUT', 'power_out', 'right'),
        ('6', 'FLT', 'open_collector', 'right'), ('7', 'ILM', 'passive', 'right'),
        ('8', 'OVCSEL', 'passive', 'right'),
    ], 'Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm',
       'https://www.ti.com/lit/ds/symlink/tps2596.pdf'),
    'TEN_3-1211N': ([
        ('22', 'VIN+', 'power_in', 'left'), ('23', 'VIN+', 'power_in', 'left'),
        ('2', 'VIN-', 'power_in', 'left'), ('3', 'VIN-', 'power_in', 'left'),
        ('14', 'VOUT+', 'power_out', 'right'), ('16', 'VOUT-', 'power_out', 'right'),
        ('11', 'NC', 'no_connect', 'right'),
    ], 'CN105:TEN_3-1211N', 'https://www.tracopower.com/sites/default/files/products/datasheets/ten3n_datasheet.pdf'),
}

# GPIO map follows the ESP32-S3-WROOM-1 module-pad numbering.
part('RF_Module:ESP32-S3-WROOM-1', 'U101', 'ESP32-S3-WROOM-1-N8', 110.49, 77.47, {
    '1': 'GND', '2': 'HOST_3V3', '3': 'ESP_EN', '4': 'ESP_TH_TX',
    '5': 'ESP_TH_RX', '6': 'ESP_HP_TX', '7': 'ESP_HP_RX',
    '12': 'SEC_TX', '17': 'SEC_RX', '18': 'ETH_CS_N', '19': 'ETH_MOSI',
    '20': 'ETH_SCLK', '21': 'ETH_MISO', '22': 'ETH_RESET_N', '8': 'ETH_IRQ_N',
    '9': 'HEARTBEAT_GATE', '13': 'USB_DM_ESP', '14': 'USB_DP_ESP', '27': 'ESP_BOOT_N',
    '40': 'GND', '41': 'GND',
})
part('Connector_Generic:Conn_01x06', 'J101', 'WIZ850io J1 - SPI', 218.44, 45.72, {
    '1': 'GND', '2': 'GND', '3': 'ETH_MOSI', '4': 'ETH_SCLK', '5': 'ETH_CS_N', '6': 'ETH_IRQ_N',
}, footprint='Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical')
part('Connector_Generic:Conn_01x06', 'J102', 'WIZ850io J2 - Power and control', 218.44, 73.66, {
    '1': 'GND', '2': 'HOST_3V3', '3': 'HOST_3V3', '5': 'ETH_RESET_N', '6': 'ETH_MISO',
}, footprint='Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical')
part('S05B-PASK-2:S05B-PASK-2LFSN', 'J103', 'SECONDARY CN105', 337.82, 144.78, {
    '2': 'SEC_GND', '3': 'SEC_CASSETTE_5V_SENSE',
    '4': 'SEC_FROM_CASSETTE', '5': 'SEC_TO_CASSETTE',
}, footprint='S05B-PASK-2:CONN_S05B-PASK-2_JST')
part('Isolator:ISO7721DWV', 'U102', 'ISO7721DWV', 261.62, 144.78, {
    '1': 'HOST_3V3', '2': 'SEC_RX', '3': 'SEC_TX', '4': 'GND',
    '5': 'SEC_GND', '6': 'SEC_TX_ISOLATED', '7': 'SEC_FROM_CASSETTE', '8': 'SEC_5V',
})
part('74xGxx:74LVC1G126', 'U111', 'SN74LVC1G126DBVR', 368.3, 170.18, {
    '1': 'SEC_TX_ENABLE', '2': 'SEC_TX_ISOLATED', '3': 'SEC_GND',
    '4': 'SEC_TX_BUFFERED', '5': 'SEC_5V',
}, footprint='Package_TO_SOT_SMD:SOT-23-5')
for reference, value, x, y, pin1, pin2 in [
    ('R109', '10k', 332.74, 182.88, 'SEC_CASSETTE_5V_SENSE', 'SEC_TX_ENABLE'),
    ('R110', '100k', 347.98, 182.88, 'SEC_TX_ENABLE', 'SEC_GND'),
    ('R111', '100R', 400.05, 170.18, 'SEC_TX_BUFFERED', 'SEC_TO_CASSETTE'),
]:
    part('Device:R', reference, value, x, y, {'1': pin1, '2': pin2},
         footprint='Resistor_SMD:R_0603_1608Metric')
part('CN105:TEN_3-1211N', 'U103', 'TEN 3-1211N', 110.49, 175.26, {
    '22': 'HOST_12V', '23': 'HOST_12V', '2': 'GND', '3': 'GND', '16': 'SEC_GND', '14': 'SEC_5V',
})
part('Regulator_Linear:AP2112K-3.3', 'U104', 'AP2112K-3.3', 203.2, 121.92, {
    '1': '+5V', '2': 'GND', '3': '+5V', '5': '+3V3',
})
part('Regulator_Switching:TSR_1-2433', 'U105', 'TSR 1-2433 bench candidate', 93.98, 121.92, {
    '1': 'HOST_12V', '2': 'GND', '3': 'HOST_3V3',
})
part('CN105:TPS259620DDAR', 'U110', 'TPS259620DDAR', 317.5, 190.5, {
    '1': 'GND', '2': 'HOST_SLEW', '3': 'HOST_UVLO', '4': '+12V',
    '5': 'HOST_12V', '7': 'HOST_ILM', '9': 'GND',
})
for reference, value, x, y, pin1, pin2 in [
    ('R106', '64.9k', 228.6, 185.42, '+12V', 'HOST_UVLO'),
    ('R107', '10k', 228.6, 203.2, 'HOST_UVLO', 'GND'),
    ('R108', '2.21k', 382.27, 190.5, 'HOST_ILM', 'GND'),
]:
    part('Device:R', reference, value, x, y, {'1': pin1, '2': pin2},
         footprint='Resistor_SMD:R_0603_1608Metric')
part('Device:C', 'C107', '22n', 266.7, 190.5, {'1': 'HOST_SLEW', '2': 'GND'},
     footprint='Capacitor_SMD:C_0603_1608Metric')
part('Device:C', 'C108', '100n', 317.5, 127, {'1': 'SEC_5V', '2': 'SEC_GND'},
     footprint='Capacitor_SMD:C_0603_1608Metric')
part('Device:C', 'C109', '1u / 25V', 193.04, 185.42, {'1': '+12V', '2': 'GND'},
     footprint='Capacitor_SMD:C_0805_2012Metric')
part('Device:C', 'C110', '100n', 360.68, 194.31, {'1': 'SEC_5V', '2': 'SEC_GND'},
     footprint='Capacitor_SMD:C_0603_1608Metric')
part('Transistor_FET:2N7002', 'Q101', '2N7002', 328.93, 80.01, {
    '1': 'HEARTBEAT_GATE', '2': 'GND', '3': '~{HOST_ACTIVE}',
})
for reference, x, y, input_net, output_net in [
    ('U106', 66.04, 251.46, 'ESP_TH_TX', 'HOST_TH_TX_3V3'),
    ('U107', 165.1, 251.46, 'HOST_TH_RX_3V3', 'ESP_TH_RX'),
    ('U108', 264.16, 251.46, 'ESP_HP_TX', 'HOST_HP_TX_3V3'),
    ('U109', 363.22, 251.46, 'HOST_HP_RX_3V3', 'ESP_HP_RX'),
]:
    part('74xGxx:74LVC1G17', reference, 'SN74LVC1G17DBVR', x, y, {
        '2': input_net, '3': 'GND', '4': output_net, '5': 'HOST_3V3',
    }, footprint='Package_TO_SOT_SMD:SOT-23-5')
part('Connector:USB_C_Receptacle_USB2.0_16P', 'J104', 'USB-C bench programming', 332.74, 44.45, {
    'S1': 'USB_SHIELD',
    'A1': 'GND', 'A12': 'GND', 'B1': 'GND', 'B12': 'GND',
    'A4': 'USB_VBUS', 'A9': 'USB_VBUS', 'B4': 'USB_VBUS', 'B9': 'USB_VBUS',
    'A5': 'USB_CC1', 'B5': 'USB_CC2', 'A6': 'USB_DP', 'B6': 'USB_DP',
    'A7': 'USB_DM', 'B7': 'USB_DM',
}, footprint='Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal')
part('Power_Protection:TPD2EUSB30', 'D101', 'TPD2EUSB30ADRTR', 332.74, 111.76, {
    '1': 'USB_DP', '2': 'USB_DM', '3': 'GND',
})
for reference, value, x, y, pin1, pin2 in [
    ('R112', '22R', 360.68, 102.87, 'USB_DP', 'USB_DP_ESP'),
    ('R113', '22R', 388.62, 102.87, 'USB_DM', 'USB_DM_ESP'),
    ('R114', '0R', 388.62, 53.34, 'USB_SHIELD', 'GND'),
]:
    part('Device:R', reference, value, x, y, {'1': pin1, '2': pin2},
         footprint='Resistor_SMD:R_0603_1608Metric')
part('Device:C', 'C111', '10u', 69.85, 50.8, {'1': 'HOST_3V3', '2': 'GND'},
     footprint='Capacitor_SMD:C_0805_2012Metric')
part('Device:C', 'C112', '100n', 86.36, 38.1, {'1': 'HOST_3V3', '2': 'GND'},
     footprint='Capacitor_SMD:C_0603_1608Metric')
part('Device:R', 'R102', '5.1k', 369.57, 34.29, {'1': 'USB_CC1', '2': 'GND'},
     footprint='Resistor_SMD:R_0603_1608Metric')
part('Device:R', 'R103', '5.1k', 392.43, 34.29, {'1': 'USB_CC2', '2': 'GND'},
     footprint='Resistor_SMD:R_0603_1608Metric')
for reference, x, y, signal in [
    ('R104', 45.72, 55.88, 'ESP_EN'),
    ('R105', 45.72, 76.2, 'ESP_BOOT_N'),
]:
    part('Device:R', reference, '10k', x, y, {'1': 'HOST_3V3', '2': signal},
         footprint='Resistor_SMD:R_0603_1608Metric')
part('Device:C', 'C106', '1u', 45.72, 96.52, {'1': 'ESP_EN', '2': 'GND'},
     footprint='Capacitor_SMD:C_0805_2012Metric')
for reference, name, x, y, signal in [
    ('SW101', 'RESET', 172.72, 46.99, 'ESP_EN'),
    ('SW102', 'BOOT', 172.72, 64.77, 'ESP_BOOT_N'),
]:
    part('Switch:SW_Push', reference, name, x, y, {'1': signal, '2': 'GND'},
         footprint='Button_Switch_SMD:SW_SPST_PTS645Sx43SMTR92')
part('Device:R', 'R101', '100k', 360.68, 80.01, {'1': 'HEARTBEAT_GATE', '2': 'GND'},
     footprint='Resistor_SMD:R_0603_1608Metric')
for reference, value, x, y, positive in [
    ('C101', '1u', 172.72, 121.92, '+5V'),
    ('C102', '1u', 233.68, 121.92, '+3V3'),
    ('C103', '10u', 63.5, 121.92, 'HOST_12V'),
    ('C104', '22u', 132.08, 121.92, 'HOST_3V3'),
    ('C105', '100n', 241.3, 175.26, 'HOST_3V3'),
]:
    part('Device:C', reference, value, x, y, {'1': positive, '2': 'GND'},
         footprint='Capacitor_SMD:C_0805_2012Metric')

# Rev A schematic work in progress. Open seams are called out on the sheet.
for y, note in [
    (205.74, 'Check secondary cassette power-off injection before equipment connection.'),
    (213.36, 'TPS259620 bench settings: approximately 420 mA and 9 V UVLO.'),
    (220.98, 'USB programming: isolated bench supply with all cassette harnesses unplugged.'),
]:
    items.append(f'(text {quoted(note)} (at 40.64 {y} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid "{uuid4()}"))')

child = target / 'controller-interfaces.kicad_sch'
if child.exists():
    raise FileExistsError('Use the original upstream root when rebuilding the initial draft.')
sheet_items = '\n '.join(items)
child.write_text(f'''(kicad_sch (version 20250114) (generator "eeschema")
 (uuid "{sheet_id}") (paper "A3")
 (title_block (title "CN105 room controller - added interface circuits") (rev "Draft A"))
 (lib_symbols {' '.join(definitions.values())})
 {sheet_items}
)\n'''.replace('\r', ''), encoding='utf8')

source = re.sub(r'(?ms)^\t\(label "(HOST_(?:HP|TH)_(?:RX|TX)_3V3|~\{HOST_ACTIVE\})".*?^\t\)',
                lambda match: global_label(match[1], *(
                    float(v) for v in re.search(r'\(at ([^ ]+) ([^ ]+) ([^)]+)\)', match[0]).groups()
                )), source)
source = source.replace('(project "olimex-uext"', '(project "cn105-controller"')
source = float_mounting_holes(source, libraries)
source = re.sub(r'(?ms)^\t\(symbol\n.*?^\t\)',
                lambda match: match[0].replace('(dnp no)', '(dnp yes)').replace('(on_board yes)', '(on_board no)')
                if re.search(r'\(property "Reference" "J[236]"', match[0]) else match[0], source)
source = re.sub(r'(?ms)^\t\(wire\n.*?^\t\)',
                lambda match: '' if '(xy 224.79 24.13) (xy 243.84 24.13)' in match[0] else match[0], source)
source = re.sub(r'(?ms)^\t{2}\(symbol "SN74LVC2G53DCT3:[^"]+".*?^\t{2}\)',
                lambda match: re.sub(r'\(pin (?:input|output) line((?:(?!\(pin ).)*?\(name "(?:COM|Y1|Y2)")',
                                     r'(pin passive line\1', match[0], flags=re.S), source)
source = source.replace('(title "Olimex UEXT Failsafe Interposer for mUART")',
                        '(title "CN105 room controller - derived mUART fail-safe")')
source = source.replace('(rev "2024.5")', '(rev "Draft A")')
source = source.replace('(comment 2 "forge.km6g/kpfleming/muart-failsafe")',
                        '(comment 2 "Derived from mUART 2024.5 d558e3e5f77b; see project README")')
sheet = f'''(sheet (at 218.44 185.42) (size 50.8 12.7) (fields_autoplaced yes)
 (stroke (width 0.1524) (type default)) (fill (color 0 0 0 0))
 (uuid "{sheet_id}")
 (property "Sheetname" "Controller interfaces" (at 218.44 184.15 0) (effects (font (size 1.27 1.27)) (justify left bottom)))
 (property "Sheetfile" "controller-interfaces.kicad_sch" (at 218.44 199.39 0) (effects (font (size 1.27 1.27)) (justify left top)))
 (instances (project "cn105-controller" (path "/{root_id}" (page "2")))))'''
root.write_text(source.rstrip()[:-1] + sheet +
                f'\n(no_connect (at 243.84 24.13) (uuid "{uuid4()}"))\n)\n', encoding='utf8')
custom_library = [definitions[f'CN105:{name}'].replace(f'"CN105:{name}"', f'"{name}"', 1)
                  for name in custom_symbols]
(target / 'CN105.kicad_sym').write_text(
    '(kicad_symbol_lib (version 20231120) (generator "kicad_symbol_editor")\n'
    + '\n'.join(custom_library) + '\n)\n', encoding='utf8')
(target / 'draft-expected.json').write_text(json.dumps(expected_nets), encoding='utf8')
