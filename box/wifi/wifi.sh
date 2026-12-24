#!/bin/sh
# The box's WiFi (/bin/wifi). Called by init, the deck, wpa_cli (actions) and udhcpc (address).
# State for the deck in /tmp/wifi.state, /tmp/wifi.networks, /tmp/wifi.saved. Networks live in /tmp/w.conf (600).
W="wpa_cli -p /tmp/wpa -i wlan0"
C=/tmp/w.conf

read() {
	$W status > /tmp/wifi.state.n 2>/dev/null
	ifconfig wlan0 2>/dev/null | grep -o 'inet addr:[0-9.]*' | sed 's/inet addr:/ip_box=/' >> /tmp/wifi.state.n
	mv /tmp/wifi.state.n /tmp/wifi.state
	$W list_networks 2>/dev/null | tail -n +2 > /tmp/wifi.saved.n; mv /tmp/wifi.saved.n /tmp/wifi.saved
}

# the name in hex, as wpa_supplicant accepts it: so any character gets through
esa() { printf %s "$1" | hexdump -v -e '/1 "%02x"'; }

id_di() {   # id of the saved network with this name, or nothing
	h=$(esa "$1")
	for i in $($W list_networks | tail -n +2 | cut -f1); do
		s=$($W get_network $i ssid)
		if [ "$s" = "$h" ] || [ "$s" = "\"$1\"" ]; then echo $i; return; fi
	done
}

set_to() {   # set ID NAME [PASSWORD]
	$W set_network $1 ssid $(esa "$2") > /dev/null
	if [ -n "$3" ]; then $W set_network $1 psk "\"$3\"" > /dev/null; else $W set_network $1 key_mgmt NONE > /dev/null; fi
}

# at boot the deck may ask before wpa_supplicant is ready: wait up to 30 s
case "$1" in start|deconfig|bound|renew|wlan0) ;; *)
	n=0; while [ ! -S /tmp/wpa/wlan0 ] && [ $n -lt 30 ]; do sleep 1; n=$((n+1)); done ;;
esac

case "$1" in
start)
	if [ ! -e /sys/class/net/wlan0 ]; then
		insmod /lib/ssv.ko tu_stacfgpath=/lib/firmware/ssv6x5x-wifi.cfg || exit 1
		rm -f /lib/ssv.ko   # the module is already in memory: the file would cost another MB
	fi
	umask 077
	[ -s $C ] || printf 'ctrl_interface=/tmp/wpa\nupdate_config=1\n' > $C
	ifconfig wlan0 up
	[ -S /tmp/wpa/wlan0 ] || wpa_supplicant -B -i wlan0 -D nl80211 -c $C
	sleep 1
	[ -s /tmp/wpa_cli.pid ] && kill -0 $(cat /tmp/wpa_cli.pid) 2>/dev/null || $W -P /tmp/wpa_cli.pid -a /bin/wifi -B
	$0 search
	;;
wlan0)   # wpa_cli actions: $2 = CONNECTED or DISCONNECTED
	kill $(cat /tmp/udhcpc.pid 2>/dev/null) 2>/dev/null
	[ "$2" = CONNECTED ] && udhcpc -i wlan0 -s /bin/wifi -p /tmp/udhcpc.pid -b -S > /dev/null 2>&1
	[ "$2" = DISCONNECTED ] && { ifconfig wlan0 0.0.0.0; route del default dev wlan0 2>/dev/null; }
	read
	;;
deconfig) ifconfig $interface 0.0.0.0; read ;;
bound|renew)
	ifconfig $interface $ip netmask ${subnet:-255.255.255.0}
	while route del default dev $interface 2>/dev/null; do :; done
	for r in $router; do route add default gw $r dev $interface; done
	: > /tmp/resolv.conf; for d in $dns; do echo "nameserver $d" >> /tmp/resolv.conf; done
	read
	;;
search)
	$W scan > /dev/null; sleep 4
	$W scan_results | tail -n +2 > /tmp/wifi.networks.n; mv /tmp/wifi.networks.n /tmp/wifi.networks
	read
	;;
read) read ;;
connect)   # connect NAME [PASSWORD]: adds or updates it, then selects it
	i=$(id_di "$2")
	[ -n "$i" ] || { i=$($W add_network | tail -1); set_to $i "$2" "$3"; }
	[ -n "$3" ] && set_to $i "$2" "$3"
	$W select_network $i > /dev/null
	for j in $($W list_networks | tail -n +2 | cut -f1); do $W enable_network $j > /dev/null; done
	$W save_config > /dev/null
	read
	;;
remember)   # remember NAME PASSWORD: from deckd, without changing the network in use
	[ -n "$(id_di "$2")" ] && exit 0
	i=$($W add_network | tail -1)
	set_to $i "$2" "$3"
	$W enable_network $i > /dev/null
	$W save_config > /dev/null
	read
	;;
forget)
	i=$(id_di "$2")
	[ -n "$i" ] && $W remove_network $i > /dev/null && $W save_config > /dev/null
	read
	;;
esac
