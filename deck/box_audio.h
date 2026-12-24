/* The box's speaker: raw ALSA (ioctl, no alsa-lib) on the F133 codec -> line out -> amplifier (PH9, device tree).
 * deckd streams 48 kHz 16-bit stereo on the port it gives (S box_audio <port>, 0 = off) when something plays on the box (podcasts with the PC off); a thread
 * reads it and writes it, so the interface never waits. Volume in software (0-100). */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <sound/asound.h>

#define BA_RATE 48000
#define BA_PERIOD 1024

static volatile int ba_volume = 70, ba_port, ba_playing;
static char ba_host[64];

static void ba_mask(struct snd_pcm_hw_params *p, int n, unsigned v)
{
	struct snd_mask *m = &p->masks[n - SNDRV_PCM_HW_PARAM_FIRST_MASK];
	memset(m, 0, sizeof *m);
	m->bits[v >> 5] |= 1u << (v & 31);
}

static void ba_int(struct snd_pcm_hw_params *p, int n, unsigned v)
{
	struct snd_interval *i = &p->intervals[n - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
	i->min = i->max = v;
	i->integer = 1;
}

/* line out on and loud enough: the volume is done in software */
static void ba_mixer(void)
{
	int fd = open("/dev/snd/controlC0", O_RDWR);
	if (fd < 0) return;
	struct snd_ctl_elem_list l = { 0 };
	if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_LIST, &l) == 0 && l.count) {
		struct snd_ctl_elem_id *ids = calloc(l.count, sizeof *ids);
		l.space = l.count;
		l.pids = ids;
		if (ids && ioctl(fd, SNDRV_CTL_IOCTL_ELEM_LIST, &l) == 0)
			for (unsigned i = 0; i < l.used; i++) {
				const char *n = (const char *)ids[i].name;
				if (!strstr(n, "LINEOUT") && !strstr(n, "HPOUT") && !strstr(n, "Headphone") && !strstr(n, "DAC") && !strstr(n, "Speaker")) continue;
				struct snd_ctl_elem_info in = { .id = ids[i] };
				if (ioctl(fd, SNDRV_CTL_IOCTL_ELEM_INFO, &in)) continue;
				struct snd_ctl_elem_value v = { .id = ids[i] };
				for (unsigned c = 0; c < in.count && c < 2; c++)
					v.value.integer.value[c] = in.type == SNDRV_CTL_ELEM_TYPE_BOOLEAN ? 1 : in.value.integer.max * 9 / 10;
				if (in.type == SNDRV_CTL_ELEM_TYPE_BOOLEAN || in.type == SNDRV_CTL_ELEM_TYPE_INTEGER)
					ioctl(fd, SNDRV_CTL_IOCTL_ELEM_WRITE, &v);
			}
		free(ids);
	}
	close(fd);
}

static int ba_open(void)
{
	int fd = open("/dev/snd/pcmC0D0p", O_RDWR);
	if (fd < 0) return -1;
	struct snd_pcm_hw_params hw;
	memset(&hw, 0, sizeof hw);
	for (int n = SNDRV_PCM_HW_PARAM_FIRST_MASK; n <= SNDRV_PCM_HW_PARAM_LAST_MASK; n++)
		memset(&hw.masks[n - SNDRV_PCM_HW_PARAM_FIRST_MASK], 0xff, sizeof hw.masks[0]);
	for (int n = SNDRV_PCM_HW_PARAM_FIRST_INTERVAL; n <= SNDRV_PCM_HW_PARAM_LAST_INTERVAL; n++)
		hw.intervals[n - SNDRV_PCM_HW_PARAM_FIRST_INTERVAL].max = ~0u;
	hw.rmask = ~0u;
	hw.info = ~0u;
	ba_mask(&hw, SNDRV_PCM_HW_PARAM_ACCESS, SNDRV_PCM_ACCESS_RW_INTERLEAVED);
	ba_mask(&hw, SNDRV_PCM_HW_PARAM_FORMAT, SNDRV_PCM_FORMAT_S16_LE);
	ba_mask(&hw, SNDRV_PCM_HW_PARAM_SUBFORMAT, SNDRV_PCM_SUBFORMAT_STD);
	ba_int(&hw, SNDRV_PCM_HW_PARAM_CHANNELS, 2);
	ba_int(&hw, SNDRV_PCM_HW_PARAM_RATE, BA_RATE);
	ba_int(&hw, SNDRV_PCM_HW_PARAM_PERIOD_SIZE, BA_PERIOD);
	ba_int(&hw, SNDRV_PCM_HW_PARAM_PERIODS, 4);
	if (ioctl(fd, SNDRV_PCM_IOCTL_HW_PARAMS, &hw)) { fprintf(stderr, "audio: hw_params %s\n", strerror(errno)); close(fd); return -1; }
	struct snd_pcm_sw_params sw;
	memset(&sw, 0, sizeof sw);
	sw.tstamp_mode = SNDRV_PCM_TSTAMP_NONE;
	sw.period_step = 1;
	sw.avail_min = BA_PERIOD;
	sw.start_threshold = BA_PERIOD * 2;
	sw.stop_threshold = BA_PERIOD * 4;
	sw.boundary = BA_PERIOD * 4;
	while (sw.boundary * 2 <= 0x7fffffffUL - BA_PERIOD * 4) sw.boundary *= 2;
	if (ioctl(fd, SNDRV_PCM_IOCTL_SW_PARAMS, &sw) || ioctl(fd, SNDRV_PCM_IOCTL_PREPARE)) { close(fd); return -1; }
	return fd;
}

static int ba_write(int fd, int16_t *b, int frames)
{
	int v = ba_volume;
	for (int i = 0; i < frames * 2; i++) b[i] = (int16_t)(b[i] * v * v / 10000);    /* perceived volume: square */
	while (frames > 0) {
		struct snd_xferi x = { .buf = b, .frames = frames };
		if (ioctl(fd, SNDRV_PCM_IOCTL_WRITEI_FRAMES, &x)) {
			if (errno == EPIPE) { ioctl(fd, SNDRV_PCM_IOCTL_PREPARE); continue; }   /* underrun: start again */
			return -1;
		}
		frames -= (int)x.result;
		b += x.result * 2;
	}
	return 0;
}

/* the thread: while deckd wants the box to play, connect to it and play what comes */
static void *ba_thread(void *arg)
{
	(void)arg;
	static int16_t buf[BA_PERIOD * 2];
	for (;;) {
		int port = ba_port;
		if (!port || !ba_host[0]) { usleep(200000); continue; }
		int s = socket(AF_INET, SOCK_STREAM, 0);
		struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port) };
		inet_pton(AF_INET, ba_host, &a.sin_addr);
		if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a)) { if (s >= 0) close(s); sleep(1); continue; }
		ba_mixer();
		int fd = ba_open();
		ba_playing = fd >= 0;
		size_t got = 0;
		while (fd >= 0 && ba_port == port) {
			ssize_t k = recv(s, (char *)buf + got, sizeof buf - got, 0);
			if (k <= 0) break;
			got += (size_t)k;
			if (got == sizeof buf) { if (ba_write(fd, buf, BA_PERIOD)) break; got = 0; }
		}
		if (fd >= 0) { ioctl(fd, SNDRV_PCM_IOCTL_DROP); close(fd); }
		ba_playing = 0;
		close(s);
	}
	return NULL;
}

/* from the protocol: S box_audio <port|0>, S box_volume <0-100>; host = the deckd this box is connected to */
static void box_audio_set(int port, int volume, const char *host)
{
	static int started;
	ba_volume = volume < 0 ? 0 : volume > 100 ? 100 : volume;
	if (host) snprintf(ba_host, sizeof ba_host, "%s", host);
	ba_port = port;
	if (port && !started) {
		pthread_t t;
		started = !pthread_create(&t, NULL, ba_thread, NULL);
		if (started) pthread_detach(t);
	}
}
