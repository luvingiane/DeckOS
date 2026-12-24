"""The box's speaker as an output of this PC (Linux, PipeWire): a virtual output "Deck speaker", in the deck's outputs
and in the desktop's. When it is the default output, what plays into it is recorded (parec, after its volume) and
streamed to the box like an episode (podcast.BoxStream, deck/box_audio.h). The output stays across deckd restarts,
so the choice is not lost."""
import subprocess

import podcast

SINK = "casa_deck"
DESCRIPTION = "Deck speaker"


class Live(podcast.BoxStream):
    """A BoxStream from the output's monitor instead of an episode: it never ends, nothing to seek."""

    def __init__(self, port):
        super().__init__("", 0, port)

    def _start(self):
        self.ff = subprocess.Popen(["parec", "-d", SINK + ".monitor", "--format=s16le", "--rate=48000", "--channels=2",
                                    "--latency-msec=40"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        self.sent = 0


class Speaker:
    def __init__(self, port, log=print):
        self.port, self.log, self.stream = port, log, None

    def ensure(self):
        """The virtual output, created once (and again if PipeWire restarted)."""
        out = subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True, timeout=4).stdout
        if any(r.split("\t")[1:2] == [SINK] for r in out.splitlines()):
            return
        r = subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={SINK}",
                            f"sink_properties=device.description='{DESCRIPTION}' monitor.channel-volumes=true"],
                           capture_output=True, text=True, timeout=4)
        self.log("box speaker: output created" if r.returncode == 0 else f"box speaker: cannot create the output ({r.stderr.strip()})")

    def update(self, default_sink):
        """Called with the default output at every audio reading: streams while it is the deck's."""
        want = default_sink == SINK
        if want and not self.stream:
            self.stream = Live(self.port)
            self.log("box speaker: streaming to the box")
        elif not want and self.stream:
            self.stream.terminate()
            self.stream = None
            self.log("box speaker: stopped")

    def live(self):
        return self.stream is not None and self.stream.poll() is None
