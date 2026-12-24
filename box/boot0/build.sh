#!/bin/sh
# The box's boot0 and the slot.bin image (from the files installed for deckd) in ~/.cache/casa-deck/boot0: build.sh [seq]
set -e
cd "$(dirname "$0")"
O=${CASA_CACHE:-$HOME/.cache/casa-deck}/boot0; mkdir -p "$O"
CC="riscv64-linux-gnu-gcc -march=rv64gc -mabi=lp64d -mcmodel=medany -Os -ffreestanding -nostdlib -fno-builtin -fno-pic -fno-stack-protector -Wall -Wextra"
$CC -c stub.S -o "$O/stub.o"
riscv64-linux-gnu-ld -e stub -Ttext=0x20030 "$O/stub.o" -o "$O/stub.elf"
riscv64-linux-gnu-objcopy -O binary -j .text "$O/stub.elf" "$O/stub.bin"
$CC -DPAYLOAD_LEN=$(stat -c %s f133-ddr.bin) -c start.S -o "$O/start.o"
$CC -c load.c -o "$O/load.o"
riscv64-linux-gnu-ld --defsym BASE=0x24400 -T link.ld "$O/start.o" "$O/load.o" -o "$O/load.elf"
riscv64-linux-gnu-objcopy -O binary "$O/load.elf" "$O/load.bin"
# the same loader in DRAM, for the test from FEL (test.py)
riscv64-linux-gnu-ld --defsym BASE=0x43000000 -T link.ld "$O/start.o" "$O/load.o" -o "$O/test.elf"
riscv64-linux-gnu-objcopy -O binary "$O/test.elf" "$O/test.bin"
python3 pack.py boot0 "$O/stub.bin" "$O/load.bin" "$O/boot0.bin"
# the image: the same files deckd loads over FEL
D=$HOME/.local/share/carplay-deck
python3 pack.py slot "${1:-$(date +%s)}" "$D/fw_jump.bin" "$D/deck.dtb" "$D/Image" "$O/slot.bin"
ls -l "$O"/*.bin
