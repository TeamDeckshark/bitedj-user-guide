/* A dummy ALSA sequencer client that shows up as a MIDI controller, so the
 * Settings -> Device screenshots have a controller to list.
 *
 *   cc -O2 -o fake_midi_port fake_midi_port.c -lasound
 *   ./fake_midi_port "DDJ-FLX4"                (runs until killed)
 *   ./fake_midi_port "DDJ-FLX4" --fader 96     (also sends a fader position)
 *
 * With --fader VALUE (0-127) it keeps sending deck 1's channel fader at that
 * position, as the DDJ-FLX4 does (14-bit: CC 0x13 then CC 0x33 on channel 1),
 * every 200 ms. When the fader is far from BiteDJ's deck 1 volume, soft
 * takeover ignores it and the "MOVE CONTROL TO SYNC" strip stays up.
 */
#include <alsa/asoundlib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void send_cc(snd_seq_t *seq, int port, int cc, int value) {
    snd_seq_event_t ev;
    snd_seq_ev_clear(&ev);
    snd_seq_ev_set_source(&ev, port);
    snd_seq_ev_set_subs(&ev);
    snd_seq_ev_set_direct(&ev);
    snd_seq_ev_set_controller(&ev, 0, cc, value);
    snd_seq_event_output_direct(seq, &ev);
}

int main(int argc, char **argv) {
    const char *name = argc > 1 ? argv[1] : "DDJ-FLX4";
    int fader = -1;
    if (argc > 3 && strcmp(argv[2], "--fader") == 0) {
        fader = atoi(argv[3]);
        if (fader < 0 || fader > 127) {
            fprintf(stderr, "--fader takes 0-127\n");
            return 1;
        }
    }
    snd_seq_t *seq;
    if (snd_seq_open(&seq, "default", SND_SEQ_OPEN_DUPLEX, 0) < 0) {
        fprintf(stderr, "cannot open the ALSA sequencer\n");
        return 1;
    }
    snd_seq_set_client_name(seq, name);
    char port_name[128];
    snprintf(port_name, sizeof port_name, "%s MIDI 1", name);
    int port = snd_seq_create_simple_port(seq, port_name,
            SND_SEQ_PORT_CAP_READ | SND_SEQ_PORT_CAP_SUBS_READ |
            SND_SEQ_PORT_CAP_WRITE | SND_SEQ_PORT_CAP_SUBS_WRITE,
            SND_SEQ_PORT_TYPE_MIDI_GENERIC | SND_SEQ_PORT_TYPE_HARDWARE);
    if (port < 0) {
        fprintf(stderr, "cannot create the port\n");
        return 1;
    }
    if (fader < 0) {
        for (;;) {
            pause();
        }
    }
    /* Once the mapping is running it sends LED updates to this port. Read and
     * drop them, or the queue fills and BiteDJ takes the controller as lost. */
    snd_seq_nonblock(seq, 1);
    for (;;) {
        snd_seq_event_t *in;
        while (snd_seq_event_input(seq, &in) >= 0) {
        }
        send_cc(seq, port, 0x13, fader);
        send_cc(seq, port, 0x33, 0);
        usleep(200 * 1000);
    }
}
