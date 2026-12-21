#!/bin/sh
# boot0 del box e immagine slot.bin (dai file installati per deckd) in ~/.cache/casa-deck/boot0: costruisci.sh [seq]
set -e
cd "$(dirname "$0")"
O=${CASA_CACHE:-$HOME/.cache/casa-deck}/boot0; mkdir -p "$O"
CC="riscv64-linux-gnu-gcc -march=rv64gc -mabi=lp64d -mcmodel=medany -Os -ffreestanding -nostdlib -fno-builtin -fno-pic -fno-stack-protector -Wall -Wextra"
$CC -c stub.S -o "$O/stub.o"
riscv64-linux-gnu-ld -e stub -Ttext=0x20030 "$O/stub.o" -o "$O/stub.elf"
riscv64-linux-gnu-objcopy -O binary -j .text "$O/stub.elf" "$O/stub.bin"
$CC -DPAYLOAD_LEN=$(stat -c %s f133-ddr.bin) -c start.S -o "$O/start.o"
$CC -c carica.c -o "$O/carica.o"
riscv64-linux-gnu-ld --defsym BASE=0x24400 -T link.ld "$O/start.o" "$O/carica.o" -o "$O/carica.elf"
riscv64-linux-gnu-objcopy -O binary "$O/carica.elf" "$O/carica.bin"
# lo stesso caricatore in DRAM, per la prova da FEL (prova.py)
riscv64-linux-gnu-ld --defsym BASE=0x43000000 -T link.ld "$O/start.o" "$O/carica.o" -o "$O/prova.elf"
riscv64-linux-gnu-objcopy -O binary "$O/prova.elf" "$O/prova.bin"
python3 impacchetta.py boot0 "$O/stub.bin" "$O/carica.bin" "$O/boot0.bin"
# l'immagine: gli stessi file che deckd carica via FEL
D=$HOME/.local/share/carplay-deck
python3 impacchetta.py slot "${1:-$(date +%s)}" "$D/fw_jump.bin" "$D/deck.dtb" "$D/Image" "$O/slot.bin"
ls -l "$O"/*.bin
