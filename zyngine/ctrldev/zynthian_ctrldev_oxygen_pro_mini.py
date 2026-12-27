# ******************************************************************************
# ZYNTHIAN PROJECT: Zynthian Control Device Driver
#
# Zynthian Control Device Driver for "M-Audio Oxygen Pro Mini"
#
# ******************************************************************************
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of
# the License, or any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# For a full copy of the GNU General Public License see the LICENSE.txt file.
#
# ******************************************************************************

from zynautoconnect import get_midi_in_devid
from zyncoder.zyncore import lib_zyncore
from zyngine.ctrldev.zynthian_ctrldev_base import zynthian_ctrldev_zynmixer, zynthian_ctrldev_zynpad
from zyngui import zynthian_gui_config
from zynlibs.zynseq import zynseq

# ------------------------------------------------------------------------------------------------------------------
# M-Audio Oxygen Pro Mini, in DAW mode
#
# It has 4 faders, 4 knobs and 8 pads. Its own Bank and Pad Bank buttons switch them to a second set of numbers,
# so they reach 8 chains and 8 controls.
#
# Port 1: keys, wheels and sustain (channel 1), pads (channel 10), faders, knobs, encoder and Back
# Port 3: transport buttons, pad lights, and a second copy of the faders and knobs, which is ignored
#
# A pad light is a note on channel 1 with the colour as velocity: 2 bits each for red, green and blue, 64 to blink
# ------------------------------------------------------------------------------------------------------------------

PADS_CHAN = 9
BLINK = 64


class zynthian_ctrldev_oxygen_pro_mini(zynthian_ctrldev_zynpad, zynthian_ctrldev_zynmixer):

    dev_ids = ["Oxygen Pro Mini IN 1", "Oxygen Pro Mini IN 3"]
    driver_name = "Oxygen Pro Mini"
    driver_description = "Faders: chain volume, knobs: chain controls, pads: launcher, transport and navigation"

    faders_ccnum = [33, 34, 35, 36, 44, 45, 46, 47]
    knobs_ccnum = [37, 38, 39, 40, 62, 63, 75, 76]
    pads_note = [[40, 41, 42, 43, 48, 49, 50, 51],  # top row
                 [36, 37, 38, 39, 44, 45, 46, 47]]
    # The bottom lights do not use the notes of their pads
    # shortcut: lights show the first 4 chains only, extend when the lights of the second pad bank are known
    lights_note = [[40, 41, 42, 43],
                   [48, 49, 50, 51]]
    encoder_push_ccnum = 102
    encoder_ccnum = 103  # 65 a step right, 63 a step left
    back_ccnum = 104
    bank_ccnums = [110, 111]  # the keyboard switches its own bank
    lights_enable_sysex = "F0 00 01 05 7F 00 00 6B 00 01 01 F7"
    lights_by_software_sysex = "F0 00 01 05 7F 00 00 6C 00 01 03 F7"
    lights_by_keyboard_sysex = "F0 00 01 05 7F 00 00 6C 00 01 00 F7"
    transport_cuia = {117: "STOP", 118: "TOGGLE_PLAY", 119: "TOGGLE_RECORD"}

    def __init__(self, state_manager, idev_in, idev_out=None):
        super().__init__(state_manager, idev_in, idev_out)
        self.cols = 8
        self.rows = 2
        self.daw_port = (get_midi_in_devid(idev_in) or "").endswith("IN 3")
        # Keys must reach the chains, pads must not
        self.unroute_from_chains = True if self.daw_port else 1 << PADS_CHAN

    def init(self):
        self.send_sysex(self.lights_enable_sysex)
        self.send_sysex(self.lights_by_software_sysex)
        super().init()

    def end(self):
        super().end()
        self.send_sysex(self.lights_by_keyboard_sysex)

    def send_sysex(self, data):
        if self.daw_port and self.idev_out is not None:
            msg = bytes.fromhex(data)
            lib_zyncore.dev_send_midi_event(self.idev_out, msg, len(msg))

    def set_light(self, row, col, colour):
        if self.daw_port and self.idev_out is not None and col < len(self.lights_note[row]):
            lib_zyncore.dev_send_note_on(self.idev_out, 0, self.lights_note[row][col], colour)

    @staticmethod
    def get_light_colour(colour):
        """Nearest colour of the pads for an entry of the launcher's colour tables"""
        red, green, blue = (round(int(colour["rgb"][i:i + 2], 16) / 85) for i in (1, 3, 5))
        return red | green << 2 | blue << 4

    def light_off(self):
        for row, notes in enumerate(self.lights_note):
            for col in range(len(notes)):
                self.set_light(row, col, 0)

    def pad_off(self, col, row):
        self.set_light(row, col, 0)

    def update_pad(self, row, col, pad_info):
        if col >= self.cols:
            return  # there is no pad for the phrase launcher
        colour = 0
        if pad_info and pad_info["repeat"]:
            state = pad_info["state"]
            if state == zynseq.SEQ_PLAYING:
                colour = self.get_light_colour(zynthian_gui_config.LAUNCHER_PLAYING_COLOUR)
            elif state == zynseq.SEQ_STARTING:
                colour = self.get_light_colour(zynthian_gui_config.LAUNCHER_STARTING_COLOUR) | BLINK
            elif state in (zynseq.SEQ_STOPPING, zynseq.SEQ_STOPPING_SYNC):
                colour = self.get_light_colour(zynthian_gui_config.LAUNCHER_STOPPING_COLOUR) | BLINK
            elif not pad_info["empty"] and pad_info["group"] < len(zynthian_gui_config.LAUNCHER_COLOUR):
                colour = self.get_light_colour(zynthian_gui_config.LAUNCHER_COLOUR[pad_info["group"]])
        self.set_light(row, col, colour)

    def midi_event(self, ev):
        evtype = (ev[0] >> 4) & 0x0F
        chan = ev[0] & 0x0F
        num = ev[1] & 0x7F
        val = ev[2] & 0x7F
        if self.daw_port:
            if evtype == 0xB and val and num in self.transport_cuia:
                self.state_manager.send_cuia(self.transport_cuia[num])
            return True
        if chan == PADS_CHAN:
            if evtype == 0x9 and val:
                self.launch(num)
            return True
        if chan != 0 or evtype != 0xB:
            return False
        if num in self.faders_ccnum:
            self.set_mixer_param("level", self.scroll_h + self.faders_ccnum.index(num), val / 127)
        elif num in self.knobs_ccnum:
            try:
                zctrl = self.chain_manager.get_active_chain().zctrls[self.knobs_ccnum.index(num)]
            except (AttributeError, IndexError):
                return False  # Allows learning when the chain has no control for this knob
            if zctrl.midi_cc_mode == -1:
                zctrl.midi_cc_mode_set(0)  # absolute: detection takes a first value near the centre for an endless knob
            zctrl.midi_control_change(val)
        elif num == self.encoder_ccnum:
            self.state_manager.send_cuia("ZYNPOT", [3, val - 64])
        elif num == self.encoder_push_ccnum:
            if val:
                self.state_manager.send_cuia("ZYNSWITCH", [3, "S"])
        elif num == self.back_ccnum:
            if val:
                self.state_manager.send_cuia("BACK")
        elif num not in self.bank_ccnums:
            return False
        return True

    def launch(self, note):
        for row, notes in enumerate(self.pads_note):
            if note in notes:
                midi_chan = self.get_filtered_midi_chan_by_index(self.scroll_h + notes.index(note))
                if midi_chan is not None:
                    self.zynseq.libseq.togglePlayState(self.zynseq.scene, self.scroll_v + row, midi_chan)
                return

# ------------------------------------------------------------------------------
