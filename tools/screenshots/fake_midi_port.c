/* A do-nothing ALSA sequencer client that shows up as a MIDI controller, so
 * the Settings -> Device screenshots have a controller to list.
 *
 *   cc -O2 -o fake_midi_port fake_midi_port.c -lasound
 *   ./fake_midi_port "DDJ-FLX4"      (runs until killed)
 */
#include <alsa/asoundlib.h>
#include <stdio.h>
#include <unistd.h>

int main(int argc, char **argv) {
    const char *name = argc > 1 ? argv[1] : "DDJ-FLX4";
    snd_seq_t *seq;
    if (snd_seq_open(&seq, "default", SND_SEQ_OPEN_DUPLEX, 0) < 0) {
        fprintf(stderr, "cannot open the ALSA sequencer\n");
        return 1;
    }
    snd_seq_set_client_name(seq, name);
    char port[128];
    snprintf(port, sizeof port, "%s MIDI 1", name);
    if (snd_seq_create_simple_port(seq, port,
            SND_SEQ_PORT_CAP_READ | SND_SEQ_PORT_CAP_SUBS_READ |
            SND_SEQ_PORT_CAP_WRITE | SND_SEQ_PORT_CAP_SUBS_WRITE,
            SND_SEQ_PORT_TYPE_MIDI_GENERIC | SND_SEQ_PORT_TYPE_HARDWARE) < 0) {
        fprintf(stderr, "cannot create the port\n");
        return 1;
    }
    for (;;) {
        pause();
    }
}
