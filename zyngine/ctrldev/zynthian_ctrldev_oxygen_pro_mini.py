# ******************************************************************************
# ZYNTHIAN PROJECT: Zynthian Control Device Driver
#
# Zynthian Control Device Driver for "M-Audio Oxygen Pro Mini"
#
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
#
# Open Grand LV2: what the pads, sliders, knobs and buttons of an M-Audio Oxygen Pro Mini do on Zynthian.
# Keys, pitch, modulation and sustain go straight to the piano. For any other synth this stands aside.
#
# Recorded from the keyboard in DAW mode. Bank < and > also move the sliders and knobs between two sets.
#   port 1  sliders CC 33-36 or 44-47, knobs CC 37-40 or 62 63 75 76, Bank < > CC 110 111,
#           pads channel 10: top 40-43, bottom 36-39, and with Pad Bank top 48-51, bottom 44-47
#           big knob CC 103, 65 a step right and 63 left, its click CC 102, Back CC 104,
#           with the light of Mode on: Latch, Chord, Scale CC 54-56. ARP sends nothing
#   port 3  the sliders and knobs again under other numbers, Stop CC 117, Play CC 118, Record CC 119

import importlib.util
import logging
from pathlib import Path

from zyncoder.zyncore import lib_zyncore
from zyngine.ctrldev.zynthian_ctrldev_base import zynthian_ctrldev_base
from zyngine.zynthian_signal_manager import zynsigman

ENGINE = "JV/Open Grand"
SCREEN = Path("/zynthian/zynthian-plugins/lv2/open-grand.lv2/zynthian_widget_open_grand.py")
CC, NOTE_ON, PADS = 0xB, 0x9, 9  # message types, and the channel of the pads counted from 0
CLASHES = (75, 76, 102, 103, 104, 110, 111)  # sent on the channel of the keys, where they are stop tabs of the Conn.
# The big knob and Bank buttons are among them: they have no job, as instruments are chosen on the Zynthian

SLIDERS = {33: 0, 34: 1, 35: 2, 36: 3, 44: 4, 45: 5, 46: 6, 47: 7}
KNOBS = {37: 0, 38: 1, 39: 2, 40: 3, 62: 0, 63: 1, 75: 2, 76: 3}
PIANO_SLIDERS = ("gain", "tone", "room", "resonance") * 2
PIANO_KNOBS = ("pedal", "width", "evenness", "touch")
# On the Conn: a control of the plugin, a controller, or tabs that come on one after another
CONN_SLIDERS = ("gain", (112, 114, 111, 115, 116), "room", (103, 104, 105, 90, 106),
                9, (29, 25, 30, 26, 27, 24), (20, 15, 22, 14), (85, 86, 87))
CONN_KNOBS = ("tone", "width", 82, 3)
TOP = {9: 127, 82: 5, 3: 11}  # highest value of a controller: tempo, modifier, rhythm

CONN_PADS = {40: "Theatre", 41: "Tibias", 42: "Strings", 43: "Reeds", 36: "Percussion", 37: "Full Organ", 38: "Cancel"}
MODE_BUTTONS = {54: 71, 55: 72, 56: 73}  # to the Conn's Mandolin, Piano, Guitar
MODULATION = 1
SUSTAIN, HEAVY = 64, {85: 127, 86: 127, 87: 127, 89: 0}  # the organ ignores a sustain pedal, so it gives fast, heavy tremolo
CHORUS_PAD, RHYTHM_PADS = 39, (48, 49, 50, 51, 44, 45, 46, 47)


class zynthian_ctrldev_oxygen_pro_mini(zynthian_ctrldev_base):

    dev_ids = ["Oxygen Pro Mini IN 1", "Oxygen Pro Mini IN 3"]
    driver_name = "Oxygen Pro Mini (Open Grand)"
    driver_description = "Sliders, knobs, pads and buttons for Open Grand"
    before = None  # the tremolo tabs as they were when the pedal went down
    screen = None  # the module that draws the Conn, which knows its tabs

    def __init__(self, state_manager, idev_in, idev_out=None):
        super().__init__(state_manager, idev_in, idev_out)
        from zynautoconnect import get_midi_in_devid
        self.second = (get_midi_in_devid(idev_in) or "").endswith("3")
        self.unroute_from_chains = self.second  # nothing on port 3 is meant for a synth

    def signals(self):
        """Changes of the chain that the keys play. Newer versions keep the names in one place"""
        names = zynsigman if hasattr(zynsigman, "SS_SET_ACTIVE_CHAIN") else None
        return ((zynsigman.S_CHAIN_MAN, (names or self.chain_manager).SS_SET_ACTIVE_CHAIN, self.refresh),
                (zynsigman.S_STATE_MAN, (names or self.state_manager).SS_LOAD_SNAPSHOT, self.refresh))

    def init(self):
        super().init()
        for signal in self.signals():
            zynsigman.register_queued(*signal)

    def end(self):
        for signal in self.signals():
            zynsigman.unregister(*signal)
        self.claim(False)
        super().end()

    def refresh(self, **_):
        self.claim(self.piano() is not None)

    def claim(self, ours):
        """Keep the pads and the clashing buttons from the synth, or give them back"""
        if self.second:
            return
        lib_zyncore.zmip_set_ui_midi_chans(self.idev, 1 << PADS if ours else 0)
        for cc in CLASHES:
            if ours:  # moved to the channel of the pads, which stops there
                lib_zyncore.set_midi_filter_event_map(CC, 0, cc, CC, PADS, cc)
            else:
                lib_zyncore.del_midi_filter_event_map(CC, 0, cc)

    def piano(self):
        """The Open Grand that the keys play, or None"""
        chain = self.chain_manager.get_active_chain()
        for processor in chain.get_processors() if chain else ():
            if processor.eng_code == ENGINE:
                return processor

    def midi_event(self, ev):
        kind, channel = ev[0] >> 4, ev[0] & 15
        if kind not in (CC, NOTE_ON, 0x8):
            return False
        if kind == CC and channel == 0 and ev[1] == MODULATION and not self.second:
            return self.piano() is not None  # the piano has it already. This keeps Zynthian from learning it for a control
        if kind == CC and channel == 0 and ev[1] == SUSTAIN and not self.second:
            self.tremolo(ev[2] >= 64)
            return False  # the pianos sustain
        ours = self.second or channel == PADS or (kind == CC and channel == 0 and (ev[1] in SLIDERS or ev[1] in KNOBS or ev[1] in MODE_BUTTONS))
        piano = self.piano() if ours else None
        if piano is None:
            return False
        try:
            if kind == CC:
                self.control(piano, ev[1], ev[2])
            elif kind == NOTE_ON and ev[2]:
                self.pad(piano, ev[1])
        except Exception as e:
            logging.error(f"Oxygen Pro Mini: {e}")
        return True

    def conn(self, piano):
        """The tabs of the Conn, shared with its screen, or None for the other instruments"""
        if self.screen is None:
            spec = importlib.util.spec_from_file_location("open_grand_screen", SCREEN)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            zynthian_ctrldev_oxygen_pro_mini.screen = module
        instrument = piano.controllers_dict.get("instrument")
        return self.screen.shared_stops(piano) if instrument and int(instrument.value) in self.screen.CONNS else None

    def control(self, piano, cc, value):
        stops = self.conn(piano)
        if self.second:
            if value and cc in (117, 118, 119):
                self.recorder(cc)
                if stops and cc == 117:
                    self.set_stop(piano, stops, 3, 0)
            return
        if cc == 104:
            if value:
                self.state_manager.all_sounds_off()
            return
        if cc in MODE_BUTTONS:
            if value and stops:
                self.set_stop(piano, stops, MODE_BUTTONS[cc], 0 if stops[MODE_BUTTONS[cc]] else 127)
            return
        if cc in SLIDERS:
            job = (CONN_SLIDERS if stops else PIANO_SLIDERS)[SLIDERS[cc]]
        elif cc in KNOBS:
            job = (CONN_KNOBS if stops else PIANO_KNOBS)[KNOBS[cc]]
        else:
            return
        if isinstance(job, str):
            zctrl = piano.controllers_dict[job]
            zctrl.set_value(zctrl.value_min + value * zctrl.value_range / 127)
        elif isinstance(job, int):
            self.set_stop(piano, stops, job, round(value * TOP[job] / 127))
        else:
            for i, tab in enumerate(job):
                self.set_stop(piano, stops, tab, 127 if i < round(value * len(job) / 127) else 0)

    def tremolo(self, down):
        piano = self.piano()
        stops = self.conn(piano) if piano else None
        if stops and down and not self.before:
            self.before = {cc: stops[cc] for cc in HEAVY}
            for cc, value in HEAVY.items():
                self.set_stop(piano, stops, cc, value)
        elif not down and self.before:
            before, self.before = self.before, None
            for cc, value in before.items() if stops else ():
                self.set_stop(piano, stops, cc, value)

    def recorder(self, cc):
        """Zynthian's own recorder of notes. Record starts and ends a recording, Play plays the last one"""
        if cc == 119:
            self.state_manager.stop_midi_playback()
            self.state_manager.toggle_midi_record()
        else:
            self.state_manager.stop_midi_record()  # saves it
            self.state_manager.stop_midi_playback()
            if cc == 118:
                self.state_manager.start_midi_playback(None)

    def set_stop(self, piano, stops, cc, value):
        if stops.get(cc) != value:
            stops[cc] = value
            lib_zyncore.ui_send_ccontrol_change(piano.midi_chan or 0, cc, value)

    def pad(self, piano, note):
        stops = self.conn(piano)
        if stops is None:
            return
        if note in CONN_PADS:
            on = self.screen.REGISTRATIONS[CONN_PADS[note]]
            for cc in self.screen.REGISTERED:
                self.set_stop(piano, stops, cc, 127 if cc in on else 0)
            if not on:
                self.set_stop(piano, stops, 3, 0)  # Cancel is silent, so no rhythm either
        elif note == CHORUS_PAD:
            self.set_stop(piano, stops, 78, 0 if stops[78] else 127)
        elif note in RHYTHM_PADS:
            rhythm = RHYTHM_PADS.index(note) + 1
            self.set_stop(piano, stops, 3, 0 if stops[3] == rhythm else rhythm)
