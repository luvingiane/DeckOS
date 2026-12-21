#!/bin/sh
# WiFi del box (/bin/wifi). Lo chiamano init, il deck, wpa_cli (azioni) e udhcpc (indirizzo).
# Stato per il deck in /tmp/wifi.stato, /tmp/wifi.reti, /tmp/wifi.salvate. Le reti stanno in /tmp/w.conf (600).
W="wpa_cli -p /tmp/wpa -i wlan0"
C=/tmp/w.conf

leggi() {
	$W status > /tmp/wifi.stato.n 2>/dev/null
	ifconfig wlan0 2>/dev/null | grep -o 'inet addr:[0-9.]*' | sed 's/inet addr:/ip_box=/' >> /tmp/wifi.stato.n
	mv /tmp/wifi.stato.n /tmp/wifi.stato
	$W list_networks 2>/dev/null | tail -n +2 > /tmp/wifi.salvate.n; mv /tmp/wifi.salvate.n /tmp/wifi.salvate
}

# il nome in esadecimale, come lo accetta wpa_supplicant: cosi' qualunque carattere passa
esa() { printf %s "$1" | hexdump -v -e '/1 "%02x"'; }

id_di() {   # id della rete salvata con questo nome, o niente
	h=$(esa "$1")
	for i in $($W list_networks | tail -n +2 | cut -f1); do
		s=$($W get_network $i ssid)
		if [ "$s" = "$h" ] || [ "$s" = "\"$1\"" ]; then echo $i; return; fi
	done
}

imposta() {   # imposta ID NOME [PASSWORD]
	$W set_network $1 ssid $(esa "$2") > /dev/null
	if [ -n "$3" ]; then $W set_network $1 psk "\"$3\"" > /dev/null; else $W set_network $1 key_mgmt NONE > /dev/null; fi
}

# all'avvio il deck puo' chiedere prima che wpa_supplicant sia pronto: si aspetta fino a 30 s
case "$1" in avvia|deconfig|bound|renew|wlan0) ;; *)
	n=0; while [ ! -S /tmp/wpa/wlan0 ] && [ $n -lt 30 ]; do sleep 1; n=$((n+1)); done ;;
esac

case "$1" in
avvia)
	if [ ! -e /sys/class/net/wlan0 ]; then
		insmod /lib/ssv.ko tu_stacfgpath=/lib/firmware/ssv6x5x-wifi.cfg || exit 1
		rm -f /lib/ssv.ko   # il modulo e' gia' in memoria: il file costerebbe un altro MB
	fi
	umask 077
	[ -s $C ] || printf 'ctrl_interface=/tmp/wpa\nupdate_config=1\n' > $C
	ifconfig wlan0 up
	[ -S /tmp/wpa/wlan0 ] || wpa_supplicant -B -i wlan0 -D nl80211 -c $C
	sleep 1
	[ -s /tmp/wpa_cli.pid ] && kill -0 $(cat /tmp/wpa_cli.pid) 2>/dev/null || $W -P /tmp/wpa_cli.pid -a /bin/wifi -B
	$0 cerca
	;;
wlan0)   # azioni di wpa_cli: $2 = CONNECTED o DISCONNECTED
	kill $(cat /tmp/udhcpc.pid 2>/dev/null) 2>/dev/null
	[ "$2" = CONNECTED ] && udhcpc -i wlan0 -s /bin/wifi -p /tmp/udhcpc.pid -b -S > /dev/null 2>&1
	[ "$2" = DISCONNECTED ] && { ifconfig wlan0 0.0.0.0; route del default dev wlan0 2>/dev/null; }
	leggi
	;;
deconfig) ifconfig $interface 0.0.0.0; leggi ;;
bound|renew)
	ifconfig $interface $ip netmask ${subnet:-255.255.255.0}
	while route del default dev $interface 2>/dev/null; do :; done
	for r in $router; do route add default gw $r dev $interface; done
	: > /tmp/resolv.conf; for d in $dns; do echo "nameserver $d" >> /tmp/resolv.conf; done
	leggi
	;;
cerca)
	$W scan > /dev/null; sleep 4
	$W scan_results | tail -n +2 > /tmp/wifi.reti.n; mv /tmp/wifi.reti.n /tmp/wifi.reti
	leggi
	;;
leggi) leggi ;;
collega)   # collega NOME [PASSWORD]: la aggiunge o aggiorna, poi la sceglie
	i=$(id_di "$2")
	[ -n "$i" ] || { i=$($W add_network | tail -1); imposta $i "$2" "$3"; }
	[ -n "$3" ] && imposta $i "$2" "$3"
	$W select_network $i > /dev/null
	for j in $($W list_networks | tail -n +2 | cut -f1); do $W enable_network $j > /dev/null; done
	$W save_config > /dev/null
	leggi
	;;
ricorda)   # ricorda NOME PASSWORD: da deckd, senza cambiare la rete in uso
	[ -n "$(id_di "$2")" ] && exit 0
	i=$($W add_network | tail -1)
	imposta $i "$2" "$3"
	$W enable_network $i > /dev/null
	$W save_config > /dev/null
	leggi
	;;
dimentica)
	i=$(id_di "$2")
	[ -n "$i" ] && $W remove_network $i > /dev/null && $W save_config > /dev/null
	leggi
	;;
esac
