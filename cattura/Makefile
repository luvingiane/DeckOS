# make installa: i due programmi e i loro permessi KWin, solo per l'utente. Poi kbuildsycoca6.
P = /usr/share/plasma-wayland-protocols
BIN = $(HOME)/.local/bin
APP = $(HOME)/.local/share/applications
tutto: casa-cattura casa-pip casa-tocco
casa-cattura: cattura.c
	wayland-scanner client-header $(P)/zkde-screencast-unstable-v1.xml zkde.h
	wayland-scanner private-code $(P)/zkde-screencast-unstable-v1.xml zkde.c
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ cattura.c zkde.c -lwayland-client
casa-pip: pip.c
	wayland-scanner client-header $(P)/fake-input.xml finto.h
	wayland-scanner private-code $(P)/fake-input.xml finto.c
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ pip.c finto.c -lwayland-client -lxkbcommon -lm
casa-tocco: tocco.c casa-pip
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ tocco.c finto.c -lwayland-client -lm
installa: tutto
	install -Dm755 -t $(BIN) casa-cattura casa-pip casa-tocco
	mkdir -p $(APP)
	printf '[Desktop Entry]\nType=Application\nName=Cattura per il deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1\n' $(BIN)/casa-cattura > $(APP)/casa-cattura.desktop
	printf '[Desktop Entry]\nType=Application\nName=PiP dal deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=org_kde_kwin_fake_input\n' $(BIN)/casa-pip > $(APP)/casa-pip.desktop
	printf '[Desktop Entry]\nType=Application\nName=Tocchi dal deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=org_kde_kwin_fake_input\n' $(BIN)/casa-tocco > $(APP)/casa-tocco.desktop
