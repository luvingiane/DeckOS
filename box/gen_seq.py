#!/usr/bin/env python3
"""Converte la sezione [mipi_reg] di sys_config.fex in una tabella C per il driver."""
import re, sys
sec, out = False, []
for line in open(sys.argv[1]):
    line = line.strip()
    if line.startswith("["):
        sec = line == "[mipi_reg]"
        continue
    m = re.match(r'reg(\d+)\s*=\s*"([^"]+)"', line)
    if sec and m:
        v = m.group(2)
        d = re.match(r"delayms(\d+)$", v)
        if d:
            out.append(f"\t{{ 0, {{ 0 }}, {d.group(1)} }},")
        else:
            b = bytes.fromhex(v)
            assert 1 <= len(b) <= 16, v
            out.append(f"\t{{ {len(b)}, {{ " + ", ".join(f"0x{x:02x}" for x in b) + f" }}, 0 }},")
print("/* generato da gen_seq.py da sys_config.fex [mipi_reg] */")
print("static const struct he_cmd he0801a068_seq[] = {")
print("\n".join(out))
print("};")
