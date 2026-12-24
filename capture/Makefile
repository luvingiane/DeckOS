# make install: the two programs and their KWin permissions, for the user only. Then kbuildsycoca6.
P = /usr/share/plasma-wayland-protocols
BIN = $(HOME)/.local/bin
APP = $(HOME)/.local/share/applications
all: casa-capture casa-pip casa-touch
casa-capture: capture.c
	wayland-scanner client-header $(P)/zkde-screencast-unstable-v1.xml zkde.h
	wayland-scanner private-code $(P)/zkde-screencast-unstable-v1.xml zkde.c
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ capture.c zkde.c -lwayland-client
casa-pip: pip.c
	wayland-scanner client-header $(P)/fake-input.xml fake.h
	wayland-scanner private-code $(P)/fake-input.xml fake.c
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ pip.c fake.c -lwayland-client -lxkbcommon -lm
casa-touch: touch.c casa-pip
	$(CC) -O2 -Wall -Wno-unused-parameter -o $@ touch.c fake.c -lwayland-client -lm
install: all
	install -Dm755 -t $(BIN) casa-capture casa-pip casa-touch
	mkdir -p $(APP)
	printf '[Desktop Entry]\nType=Application\nName=Capture for the deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=zkde_screencast_unstable_v1\n' $(BIN)/casa-capture > $(APP)/casa-capture.desktop
	printf '[Desktop Entry]\nType=Application\nName=PiP from the deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=org_kde_kwin_fake_input\n' $(BIN)/casa-pip > $(APP)/casa-pip.desktop
	printf '[Desktop Entry]\nType=Application\nName=Touches from the deck\nExec=%s\nNoDisplay=true\nX-KDE-Wayland-Interfaces=org_kde_kwin_fake_input\n' $(BIN)/casa-touch > $(APP)/casa-touch.desktop
