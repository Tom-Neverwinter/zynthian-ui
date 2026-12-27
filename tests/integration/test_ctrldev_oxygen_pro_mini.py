"""What the controls of the M-Audio Oxygen Pro Mini do, on the real state manager."""

from types import SimpleNamespace

import pytest

from zyngine.zynthian_controller import zynthian_controller
from zyngine.ctrldev import zynthian_ctrldev_oxygen_pro_mini as module
from zynlibs.zynseq import zynseq

pytestmark = pytest.mark.integration


@pytest.fixture
def port(state_manager, monkeypatch):
    def make(name):
        monkeypatch.setattr(module, "get_midi_in_devid", lambda idev: f"Oxygen Pro Mini {name}")
        driver = module.zynthian_ctrldev_oxygen_pro_mini(state_manager, 1, 2)
        driver.calls = []
        monkeypatch.setattr(state_manager, "send_cuia", lambda *a: driver.calls.append(a))
        driver.set_mixer_param = lambda *a: driver.calls.append(a)
        driver.get_filtered_midi_chan_by_index = lambda i: i if i < 5 else None
        driver.zynseq = SimpleNamespace(scene=0, libseq=SimpleNamespace(
            togglePlayState=lambda *a: driver.calls.append(a)))
        return driver
    return make


def test_first_port(port, monkeypatch):
    d = port("IN 1")
    assert d.unroute_from_chains == 1 << 9 and d.unroute_from_chains is not True

    # Keys, bend, modulation and sustain belong to the chains
    for ev in ((0x90, 60, 99), (0x80, 60, 0), (0xE0, 0, 99), (0xB0, 1, 99), (0xB0, 64, 127)):
        assert not d.midi_event(bytes(ev))
    assert d.calls == []

    def calls(*ev):
        d.calls.clear()
        assert d.midi_event(bytes(ev))
        return d.calls

    assert calls(0xB0, 33, 127) == [("level", 0, 1.0)]
    assert calls(0xB0, 47, 0) == [("level", 7, 0.0)]
    assert calls(0x99, 40, 90) == [(0, 0, 0)]
    assert calls(0x99, 44, 90) == [(0, 1, 4)]
    assert calls(0x99, 45, 90) == []  # no chain there
    assert calls(0x99, 40, 0) == calls(0x89, 40, 0) == calls(0xB0, 110, 127) == []
    assert calls(0xB0, 103, 65) == [("ZYNPOT", [3, 1])]
    assert calls(0xB0, 103, 63) == [("ZYNPOT", [3, -1])]
    assert calls(0xB0, 104, 127) == [("BACK",)]

    zctrl = zynthian_controller(None, "level", {"value_min": 0, "value_max": 127, "is_integer": True})
    chain = SimpleNamespace(zctrls=[zctrl])
    monkeypatch.setattr(d.chain_manager, "get_active_chain", lambda: chain)
    for value in (65, 66, 20):  # the first ones look like an endless knob
        assert d.midi_event(bytes((0xB0, 37, value))) and zctrl.value == value
    assert not d.midi_event(bytes((0xB0, 38, 50)))  # free for MIDI learning


def test_daw_port(port):
    d = port("IN 3")
    assert d.unroute_from_chains is True
    for ev in ((0xB0, 118, 127), (0xB0, 118, 0), (0xB0, 119, 127), (0xB0, 117, 127), (0xB0, 12, 90)):
        assert d.midi_event(bytes(ev))
    assert d.calls == [("TOGGLE_PLAY",), ("TOGGLE_RECORD",), ("STOP",)]


def test_pad_lights(port, zyncore):
    def lights(d, state, empty=False, repeat=1, col=0):
        zyncore.log.clear()
        d.update_pad(1, col, {"state": state, "empty": empty, "repeat": repeat, "group": 0})
        return [args for name, args in zyncore.log if name == "dev_send_note_on"]

    d = port("IN 3")
    assert lights(d, zynseq.SEQ_STOPPED) == [(2, 0, 48, 0b110000)]  # the blue of the first chain
    assert lights(d, zynseq.SEQ_STOPPED, empty=True) == lights(d, zynseq.SEQ_PLAYING, repeat=0) == [(2, 0, 48, 0)]
    assert lights(d, zynseq.SEQ_PLAYING) == [(2, 0, 48, 0b001000)]
    assert lights(d, zynseq.SEQ_STARTING, col=3) == [(2, 0, 51, 64 | 0b001000)]
    assert lights(d, zynseq.SEQ_STOPPING) == [(2, 0, 48, 64 | 0b000010)]
    assert lights(d, zynseq.SEQ_PLAYING, col=4) == []  # second pad bank
    assert lights(d, zynseq.SEQ_PLAYING, col=8) == []  # the phrase launcher has no pad
    assert lights(port("IN 1"), zynseq.SEQ_PLAYING) == []
