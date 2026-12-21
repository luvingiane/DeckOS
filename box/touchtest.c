/* Prova del touch: disegna un quadrato rosso dove si tocca e scrive le coordinate nel log del kernel. */
#include <fcntl.h>
#include <linux/input.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define W 1024
#define H 600
#define EVBITS(a) ((a) / 8 + 1)

static void log_k(int k, const char *fmt, int a, int b)
{
	char buf[96];
	int n = snprintf(buf, sizeof buf, fmt, a, b);
	if (k >= 0)
		write(k, buf, n);
}

int main(void)
{
	int fb = open("/dev/fb0", O_RDWR), k = open("/dev/kmsg", O_WRONLY);
	uint32_t *p = mmap(0, W * H * 4, PROT_READ | PROT_WRITE, MAP_SHARED, fb, 0);
	int in = -1, i, x = -1, y = -1, n = 0;
	char path[32], name[64];

	if (fb < 0 || p == MAP_FAILED) { log_k(k, "TOUCH: fb non apribile %d %d\n", fb, 0); return 1; }
	memset(p, 0, W * H * 4);

	for (i = 0; i < 10 && in < 0; i++) {
		int fd;
		snprintf(path, sizeof path, "/dev/input/event%d", i);
		fd = open(path, O_RDONLY);
		if (fd < 0) continue;
		memset(name, 0, sizeof name);
		ioctl(fd, EVIOCGNAME(sizeof name - 1), name);
		log_k(k, "TOUCH: event%d trovato\n", i, 0);
		if (strstr(name, "oodix") || strstr(name, "ouch")) in = fd; else close(fd);
	}
	if (in < 0) { log_k(k, "TOUCH: nessun dispositivo touch (%d)\n", i, 0); return 2; }

	for (;;) {
		struct input_event e;
		if (read(in, &e, sizeof e) != sizeof e) continue;
		if (e.type == EV_ABS && (e.code == ABS_MT_POSITION_X || e.code == ABS_X)) x = e.value;
		if (e.type == EV_ABS && (e.code == ABS_MT_POSITION_Y || e.code == ABS_Y)) y = e.value;
		if (e.type == EV_SYN && x >= 0 && y >= 0) {
			int dx, dy;
			for (dy = -12; dy < 12; dy++)
				for (dx = -12; dx < 12; dx++) {
					int px = x + dx, py = y + dy;
					if (px >= 0 && px < W && py >= 0 && py < H) p[py * W + px] = 0x00ff0000;
				}
			if ((n++ % 8) == 0) log_k(k, "TOUCH: x=%d y=%d\n", x, y);
		}
	}
}
