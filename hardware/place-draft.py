"""Make an unrouted KiCad placement draft from the schematic XML netlist."""
import re
from math import cos, radians, sin
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4


def quote(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def footprint_source(identifier):
    library, name = identifier.split(':')
    local = output.parent / 'libraries' / f'{library}.pretty' / f'{name}.kicad_mod'
    stock = stock_footprints / f'{library}.pretty' / f'{name}.kicad_mod'
    return (local if local.exists() else stock).read_text(encoding='utf8').strip()


def placement_reference(source):
    positions = {}
    for block in re.split(r'(?m)^\t\(footprint ', source)[1:]:
        reference = re.search(r'\(property "Reference" "([^"]+)"', block)[1]
        x, y, *angle = map(float, re.search(r'(?m)^\t\t\(at ([^)]+)', block)[1].split())
        positions[reference] = (x - 60, y - 39, *angle)
    return positions


def make_footprint(comp, position):
    ref = comp.get('ref')
    identifier = comp.findtext('footprint')
    source = footprint_source(identifier)
    source = re.sub(r'^\(footprint "[^"]+"', f'(footprint {quote(identifier)}', source)
    source = re.sub(r'(?m)^\s*\((?:version|generator|generator_version) [^)]+\)\s*$', '', source)
    source = re.sub(r'\(uuid "[^"]+"\)', lambda _: f'(uuid "{uuid4()}")', source)
    source = source.replace('(property "Reference" "REF**"', f'(property "Reference" "{ref}"', 1)
    if ref in {'J1', 'J4', 'J103'}:
        source = re.sub(r'(?s)(\(property "Reference" "[^"]+".*?\(layer )"F.SilkS"',
                        r'\1"F.Fab"', source, count=1)
    source = re.sub(r'\(property "Value" "[^"]+"', lambda _: '(property "Value" ' + quote(comp.findtext('value')), source, count=1)
    path = comp.find('sheetpath').get('tstamps') + comp.findtext('tstamps')
    x, y, *angles = position
    angle = angles[0] if angles else 0
    ca, sa = cos(radians(angle)), sin(radians(angle))
    source = source.replace('(layer "F.Cu")', (
        f'(layer "F.Cu") (uuid "{uuid4()}") (at {x:g} {y:g} {angle:g}) (path "{path}")'
    ), 1)
    if comp.find('fields/field[@name="DNP"]') is not None or comp.find('property[@name="dnp"]') is not None:
        source = re.sub(r'\(attr ([^)]*)\)', r'(attr \1 dnp)', source, count=1)

    def connect_pad(match):
        pin, body = match[2], match[0]
        net = pin_nets.get((ref, pin))
        if net is not None:
            local_at = re.search(r'\(at ([-.\d]+) ([-.\d]+)', body)
            px, py = map(float, local_at.groups())
            pad_centers.setdefault((ref, pin), (x + px*ca + py*sa, y - px*sa + py*ca))
            body = body[:-1] + f'(net {net.get("code")} {quote(net.get("name"))}))'
            assigned.add((ref, pin))
        if angle:
            body = re.sub(r'\(at ([-.\d]+) ([-.\d]+)( [-.\d]+)?\)',
                          lambda p: f'(at {p[1]} {p[2]} {(float(p[3] or 0) + angle):g})', body, count=1)
        return body

    return re.sub(r'(?ms)^([\t ]+)\(pad "([^"]*)".*?^\1\)', connect_pad, source)


def box(layer, x1, y1, x2, y2):
    return (f'(gr_rect (start {x1} {y1}) (end {x2} {y2}) (stroke (width 0.15) '
            f'(type default)) (fill none) (layer "{layer}") (uuid "{uuid4()}"))')


def note(label, x, y, layer='Cmts.User'):
    return (f'(gr_text {quote(label)} (at {x} {y}) (layer "{layer}") '
            f'(uuid "{uuid4()}") (effects (font (size 1 1) (thickness 0.15))))')


def copper_keepout(name, corners):
    points = ' '.join(f'(xy {x} {y})' for x, y in corners)
    return f'''(zone (net 0) (net_name "") (layers "F.Cu" "B.Cu")
      (uuid "{uuid4()}") (name "{name}") (hatch edge 0.5)
      (connect_pads (clearance 0)) (min_thickness 0.254)
      (keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed)
        (copperpour not_allowed) (footprints allowed))
      (polygon (pts {points})))'''


def ground_zone(name, corners):
    net = next(net for net in nets if net.get('name') == name)
    points = ' '.join(f'(xy {x} {y})' for x, y in corners)
    return f'''(zone (net {net.get("code")}) (net_name "{name}") (layer "B.Cu")
      (uuid "{uuid4()}") (name "{name} bottom reference") (hatch edge 0.5)
      (connect_pads (clearance 0.3)) (min_thickness 0.25)
      (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.35))
      (polygon (pts {points})))'''


def route(start, end, corners=(), width=0.25, layer='F.Cu'):
    start_key, end_key = (tuple(pin.split('.')) for pin in (start, end))
    net = pin_nets[start_key]
    if net is not pin_nets[end_key]:
        raise ValueError(f'Mismatched route ends: {start}, {end}')
    return trace(net, (pad_centers[start_key], *corners, pad_centers[end_key]), width, layer)


def trace(net, points, width=0.25, layer='F.Cu'):
    return [
        f'(segment (start {ax:.4f} {ay:.4f}) (end {bx:.4f} {by:.4f}) '
        f'(width {width}) (layer "{layer}") (net {net.get("code")}) (uuid "{uuid4()}"))'
        for (ax, ay), (bx, by) in zip(points, points[1:])
    ]


def through_via(net, point):
    x, y = point
    return (f'(via (at {x} {y}) (size 0.65) (drill 0.3) (layers "F.Cu" "B.Cu") '
            f'(net {net.get("code")}) (uuid "{uuid4()}"))')


def crossover(start, end, entry, exit=None, corners=(), add_exit=True, width=0.25):
    start_key, end_key = (tuple(pin.split('.')) for pin in (start, end))
    net = pin_nets[start_key]
    if net is not pin_nets[end_key]:
        raise ValueError(f'Mismatched crossover ends: {start}, {end}')
    end_pad = pad_centers[end_key]
    vias = (entry,) if exit is None or not add_exit else (entry, exit)
    return [
        *trace(net, (pad_centers[start_key], entry), width=width),
        *trace(net, (entry, *corners, exit or end_pad), width=width, layer='B.Cu'),
        *([] if exit is None or not add_exit else trace(net, (exit, end_pad), width=width)),
        *(through_via(net, point) for point in vias),
    ]


def ground_tap(ref, location):
    key = (ref, '2')
    net = pin_nets[key]
    if net.get('name') not in {'GND', 'SEC_GND'}:
        raise ValueError(f'{ref} pin 2 is outside the ground domains')
    return [*trace(net, (pad_centers[key], location), width=0.28), through_via(net, location)]


def reuse_bypass_routes(source):
    stable_nets = {
        '/HOST_HP_RX_5V', '/HOST_HP_TX_5V', '/HOST_TH_RX_5V', '/HOST_TH_TX_5V',
        '/~{INPUT_SEL_3V3}', '/~{INPUT_SEL_5V}',
        'Net-(R1-Pad1)', 'Net-(R2-Pad1)', 'Net-(R14-Pad1)', 'Net-(R15-Pad1)',
    }
    old_ids = {code: name for code, name in re.findall(r'(?m)^\t\(net (\d+) "([^"]+)"\)', source)
               if name in stable_nets}
    new_ids = {net.get('name'): net.get('code') for net in nets}
    result = []
    for item in re.findall(r'(?ms)^\t\((?:segment|via)\n.*?^\t\)', source):
        old_id = re.search(r'\(net (\d+)\)', item)[1]
        if old_id not in old_ids:
            continue
        item = re.sub(r'\((start|end|at) ([-.\d]+) ([-.\d]+)\)',
                      lambda m: f'({m[1]} {float(m[2])-60:.6f} {float(m[3])-39:.6f})', item)
        if old_ids[old_id] == '/~{INPUT_SEL_5V}':
            if '(start 84.100000 74.500000)' in item and '(end 100.300000 74.500000)' in item:
                item = item.replace('(layer "B.Cu")', '(layer "F.Cu")')
            elif '(at ' in item and not re.search(r'\(at (?:100\.300000|101\.175000) ', item):
                continue
        item = item.replace(f'(net {old_id})', f'(net {new_ids[old_ids[old_id]]})')
        result.append(item)
    return result


netlist_path, reference_path, output, stock_footprints = map(Path, sys.argv[1:])
netlist = ET.parse(netlist_path).getroot()
reference_source = reference_path.read_text(encoding='utf8')
positions = placement_reference(reference_source)
positions.update({
    'J1': (94, 53.1, 180), 'J4': (108.5, 53.1, 180), 'J103': (176, 53.1, 180),
    'J101': (126.0, 51.4), 'J102': (146.32, 51.4), 'J104': (117.0, 49.1, 180),
    'H1': (84, 64), 'H2': (85, 106), 'H3': (175, 106),
    'J5': (121.5, 62),
    'U101': (128, 103.5, 180), 'U102': (154, 71), 'U104': (105, 93),
    'U103': (142, 98, 90), 'U105': (92, 105), 'U110': (90, 88),
    'U111': (165, 72), 'R109': (170, 76), 'R110': (166, 76),
    'R111': (166.3, 65), 'C110': (162, 76),
    'D101': (117, 58), 'R112': (124, 81), 'R113': (128, 81),
    'R114': (110.2, 58.5, 90), 'C111': (137, 78), 'C112': (137, 81.5),
    'U106': (105, 88), 'U107': (110, 88), 'U108': (115, 88), 'U109': (116, 83),
    'Q101': (109, 95), 'R101': (111, 98),
    'R102': (113, 56), 'R103': (119, 56), 'R104': (116, 94), 'R105': (116, 97),
    'R106': (84, 86), 'R107': (84, 89), 'R108': (84, 92),
    'C101': (100, 93), 'C102': (105, 97), 'C103': (91, 98), 'C104': (99, 97),
    'C105': (144.5, 70), 'C106': (114, 100), 'C107': (86, 95), 'C108': (162, 66.5),
    'C2': (82.45, 71.9, -90), 'C3': (87.8, 71.9, -90),
    'C4': (93.2, 71.9, -90), 'C5': (98.6, 71.9, -90),
    'C109': (95.5, 88), 'SW101': (111, 105), 'SW102': (128.5, 76.25),
})
nets = netlist.findall('nets/net')
pin_nets = {(pin.get('ref'), pin.get('pin')): net for net in nets for pin in net.findall('node')}
assigned = set()
pad_centers = {}
excluded = {'J2', 'J3', 'J6'}
components = [c for c in netlist.findall('components/comp') if c.get('ref') not in excluded]
footprints = [make_footprint(c, positions[c.get('ref')]) for c in components]
missing = [(ref, pin) for (ref, pin), net in sorted(pin_nets.items())
           if ref not in excluded and (ref, pin) not in assigned]
if missing:
    raise ValueError(f'Footprint pads missing from carrier PCB: {missing}')

net_defs = [f'(net {n.get("code")} {quote(n.get("name"))})' for n in nets]
graphics = [
    box('Edge.Cuts', 80, 45, 180, 111),
    box('Cmts.User', 124.66, 45, 147.66, 70),
    copper_keepout('Secondary domain copper separation', (
        (151, 45), (157, 45), (157, 111), (151, 111),
    )),
    ground_zone('GND', ((80.5, 45.5), (151, 45.5), (151, 110.5), (80.5, 110.5))),
    ground_zone('SEC_GND', ((157, 45.5), (179.5, 45.5), (179.5, 110.5), (157, 110.5))),
    note('WIZ850io - confirm header orientation', 137, 72.5),
    note('ESP antenna over board edge', 130, 116),
    note('ISOLATION BARRIER', 155, 103.5),
    note('DRAFT A - UNROUTED NETS REMAIN', 130, 85),
    note('MHK2', 90, 58.5, 'F.SilkS'),
    note('PRIMARY', 103.5, 58.5, 'F.SilkS'),
    note('SECONDARY', 172, 58.5, 'F.SilkS'),
]
secondary_routes = [
    *crossover('U102.7', 'J103.4', (160.7, 70.365), corners=((160.7, 62.4),)),
    *route('U111.4', 'R111.1', ((167.6, 72.95), (168.6, 71.95), (168.6, 68.5),
                               (165.475, 65.375))),
    *crossover('U111.1', 'R110.1', (162.6, 71.05), (165.175, 77.2),
               ((162.6, 74.625),)),
    *crossover('R109.2', 'R110.1', (170.825, 77.2), (165.175, 77.2), add_exit=False),
    *route('J103.3', 'R109.1', ((172, 58.75), (174, 60.75), (174, 71.175))),
    *route('U103.14', 'C110.1', ((167.4, 80.525), (164.575, 77.7),
                                (162.925, 77.7)), width=0.35),
    *route('U111.5', 'C108.1', ((166.1375, 70.25), (165.1625, 69.275),
                               (162.85, 69.275), (161.225, 67.65)), width=0.3),
    *route('C108.1', 'C110.1', ((160.4, 66.5), (157.8, 69.1), (157.8, 74.1),
                                (159.7, 76)), width=0.35),
]
power_routes = [
    *route('J1.1', 'J4.1', ((94, 50.7), (95.1, 49.6), (105, 49.6)), width=0.65, layer='B.Cu'),
    *route('J1.3', 'J4.3', ((90, 49.8), (92.3, 47.5), (101.4, 47.5), (104.5, 50.6)), width=0.5),
    *crossover('U104.1', 'J4.3', (102.2, 92.05), corners=(
        (104.5, 89.75), (104.5, 55.5),
    ), width=0.35),
    *route('U104.1', 'U104.3', ((102.2, 92.05), (102.2, 93.95)), width=0.3),
    *route('C101.1', 'U104.1', ((99.05, 92.1), (99.45, 91.7), (101.85, 91.7),
                               (102.2, 92.05)), width=0.3),
    *crossover('U110.4', 'J1.1', (87.525, 90.95), corners=(
        (88, 90.475), (88, 85.5), (83.4, 80.9), (83.4, 72.25), (87.65, 68), (87.65, 59.45),
    ), width=0.42),
    *crossover('C109.1', 'U110.4', (94.55, 89.2), (87.525, 90.95),
               ((92.8, 90.95),), add_exit=False, width=0.4),
    *route('R106.2', 'R107.1', ((84.825, 87.35),)),
    *route('U110.3', 'R106.2', ((86.2, 88.635), (85.9, 88.335), (85.9, 87.075))),
    *route('U110.7', 'R108.1', ((93.55, 87.365), (93.95, 86.965), (93.95, 85.35),
                               (93.45, 84.85), (82.3, 84.85), (81.7, 85.45), (81.7, 90.525))),
    *crossover('U110.2', 'C107.1', (86.7, 87.365), (85.225, 94.05),
               ((86.7, 92.575),)),
    *route('U110.5', 'C103.1', ((92.475, 91.3), (90.05, 93.725)), width=0.55),
    *route('C103.1', 'U105.1', ((90.05, 103.05),), width=0.55),
    *route('C104.1', 'U105.3', ((98.05, 104.03),), width=0.55),
    *crossover('U104.5', 'C102.1', (107.1, 91.0875), (104.05, 96), ((107.1, 92.95),)),
    *crossover('R13.1', 'U104.5', (106.4, 84.75), (107.1, 91.0875),
               ((107.1, 85.45),), add_exit=False, width=0.3),
    *crossover('C6.1', 'R13.1', (113.75, 73), (106.4, 84.75),
               ((113.75, 77.4),), add_exit=False, width=0.3),
    *route('Q5.1', 'R13.1', ((106.475, 83.25),), width=0.3),
    *route('U6.5', 'C6.1', ((112.55, 73.325), (113.75, 72.125)), width=0.28),
    *route('C6.1', 'C7.1', ((115.555, 71.575),), width=0.28),
    *route('C7.1', 'R3.1', ((117.405, 71.455),), width=0.28),
    *crossover('C7.1', 'J5.1', (115.675, 72.5), corners=((115.675, 67.825),), width=0.3),
]
programming_routes = [
    *route('R3.2', 'C1.1'),
    *route('C1.1', 'J5.2', ((118.65, 68.6), (119.5, 67.75), (119.5, 66.54))),
    *crossover('R104.2', 'C106.1', (116.825, 94.95), (113.05, 99),
               ((116.825, 95.225),)),
    *route('R105.2', 'U101.27', ((117.35, 97), (117.95, 96.4), (117.95, 92.75),
                               (118.45, 92.25))),
    *route('C106.1', 'SW101.1', ((109.77, 100),)),
]
bypass_routes = [
    *crossover('U2.1', 'U4.6', (86.025, 71.25), (95.54166, 77.85),
               ((86.025, 72.35), (91.525, 77.85))),
    *crossover('U3.1', 'U5.6', (91.43333, 71.25), (100.95, 77.85),
               ((94, 73.81667), (97.6, 73.81667), (100.95, 77.16667))),
    *route('J1.5', 'U2.1', ((86, 56.8), (87.2, 58), (87.2, 69.55), (86.025, 70.725))),
    *route('J1.4', 'U3.1', ((88, 61.5), (91.43333, 64.93333))),
    *route('J4.4', 'U5.1', ((102.5, 64.4), (102.25, 64.65))),
    *route('J4.5', 'U4.1', ((100.5, 57.25), (96.84166, 60.90834))),
]
ground_taps = {
    'C2': (81.4, 72.675), 'C3': (88.8, 72.675), 'C4': (94.15, 72.675),
    'C5': (99.45, 72.675), 'C6': (113.75, 69.0), 'C7': (114.65, 68.505),
    'C101': (100.95, 94.15), 'C102': (105.95, 98.2), 'C103': (91.95, 99.2),
    'C104': (99.95, 98.2), 'C105': (146.45, 70), 'C106': (114.95, 101.25),
    'C107': (86.775, 96.0), 'C108': (162.775, 65.4), 'C109': (96.45, 89.2),
    'C110': (164.15, 75.1), 'C111': (139.1, 78), 'C112': (138.875, 81.5),
}
routes = [
    *reuse_bypass_routes(reference_source),
    *route('U102.6', 'U111.2', ((160.0, 71.635), (160.365, 72))),
    *route('U102.5', 'U111.3'),
    *route('U102.8', 'C108.1', ((160.0, 69.095), (161.225, 67.87))),
    *route('U111.3', 'C110.2', ((163.8625, 74.9125),)),
    *route('R111.2', 'J103.5', ((168, 64.125),)),
    *route('U103.22', 'U103.23', width=0.5),
    *route('U103.2', 'U103.3', width=0.5),
    *secondary_routes, *power_routes, *bypass_routes, *programming_routes,
    *(item for ref, location in ground_taps.items() for item in ground_tap(ref, location)),
]
output.write_text('\n'.join([
    '(kicad_pcb (version 20241229) (generator "pcbnew") (generator_version "9.0")',
    '(general (thickness 1.6)) (paper "A4")',
    '(title_block (title "CN105 Controller - Placement Draft") (rev "A") (comment 1 "CERN-OHL-S-2.0"))',
    '''(layers (0 "F.Cu" signal) (31 "B.Cu" signal)
       (34 "B.Paste" user) (35 "F.Paste" user) (36 "B.SilkS" user) (37 "F.SilkS" user)
       (38 "B.Mask" user) (39 "F.Mask" user) (40 "Dwgs.User" user) (41 "Cmts.User" user)
       (44 "Edge.Cuts" user) (46 "B.CrtYd" user) (47 "F.CrtYd" user) (48 "B.Fab" user) (49 "F.Fab" user))''',
    '(setup (pad_to_mask_clearance 0))',
    *net_defs, *footprints, *graphics, *routes, ')',
]) + '\n', encoding='utf8')
print(f'Placed {len(footprints)} footprints, assigned {len(assigned)} pad nets.')
