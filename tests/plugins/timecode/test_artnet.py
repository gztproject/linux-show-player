# This file is part of Linux Show Player
#
# Linux Show Player is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Linux Show Player is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Linux Show Player.  If not, see <http://www.gnu.org/licenses/>.

import pytest

# `OlaClient.TIMECODE_EBU` in the fake OLA client
EBU_CODE = 1


@pytest.fixture
def ebu(plugin):
    return plugin.cue_tracker.TcFormat.EBU


@pytest.fixture
def artnet(plugin, ola):
    return plugin.artnet.Artnet()


def test_first_frame_is_sent(artnet, ola, ebu):
    # Time zero: the very first update must not be skipped
    assert artnet.send(ebu, 0) is True

    assert ola.sent == [(EBU_CODE, 0, 0, 0, 0)]


def test_skipped_update_is_not_a_failure_and_the_next_frame_is_sent(
    artnet, ola, ebu
):
    assert artnet.send(ebu, 0) is True

    # Less than a frame (40ms at 25fps) since the last one: nothing to send,
    # but this is not an error
    assert artnet.send(ebu, 33) is True
    assert len(ola.sent) == 1

    # The next valid frame is sent
    assert artnet.send(ebu, 66) is True
    assert ola.sent[-1] == (EBU_CODE, 0, 0, 0, 1)


def test_frame_boundary_is_eligible(artnet, ola, ebu):
    artnet.send(ebu, 0)

    # Just before the boundary: skipped, exactly 40ms later: sent
    assert artnet.send(ebu, 39) is True
    assert len(ola.sent) == 1
    assert artnet.send(ebu, 40) is True
    assert ola.sent == [(EBU_CODE, 0, 0, 0, 0), (EBU_CODE, 0, 0, 0, 1)]

    # And again, relative to the last frame actually sent
    artnet.send(ebu, 79)
    assert len(ola.sent) == 2
    artnet.send(ebu, 80)
    assert ola.sent[-1] == (EBU_CODE, 0, 0, 0, 2)


def test_playback_restart_before_the_last_time_is_sent(artnet, ola, ebu):
    # Play up to 10 seconds, stop, and play again from the start
    for time in (0, 40, 5_000, 10_000):
        artnet.send(ebu, time)
    sent = len(ola.sent)

    assert artnet.send(ebu, 0) is True
    assert artnet.send(ebu, 40) is True

    assert ola.sent[sent:] == [
        (EBU_CODE, 0, 0, 0, 0),
        (EBU_CODE, 0, 0, 0, 1),
    ]


def test_ebu_frame_numbering_and_the_static_hours_override(artnet, ola, ebu):
    artnet.send(ebu, 3_661_080)  # 1:01:01 and 80ms, the third frame
    artnet.send(ebu, 5_080, track=7)  # The track replaces the hours
    artnet.send(ebu, 3_661_080, track=0)  # 0 is a valid track number

    assert ola.sent == [
        (EBU_CODE, 1, 1, 1, 2),
        (EBU_CODE, 7, 0, 5, 2),
        (EBU_CODE, 0, 1, 1, 2),
    ]


@pytest.mark.parametrize("error", ("daemon", "generic"))
def test_send_failure_is_reported(plugin, artnet, ola, ebu, error):
    ola.error = (
        plugin.artnet.OLADNotRunningException()
        if error == "daemon"
        else OSError("Connection reset")
    )

    assert artnet.send(ebu, 0) is False
    assert ola.sent == []

    # A failed frame is not considered sent, the same time is sent again
    ola.error = None
    assert artnet.send(ebu, 0) is True
    assert ola.sent == [(EBU_CODE, 0, 0, 0, 0)]


def test_tracker_follows_a_cue_that_is_replayed(
    plugin, ola, ebu, call_bounded, make_cue
):
    """The cue starts at zero (tracking must not be dropped), is stopped and
    played again, while still being tracked: the console must get the new
    time right away."""
    tracker = plugin.cue_tracker.TimecodeCueTracker(plugin.artnet.Artnet(), ebu)
    cue = make_cue(replace_hours=True, track=1)

    call_bounded(tracker.track, cue)
    assert tracker.cue is cue
    assert ola.sent == [(EBU_CODE, 1, 0, 0, 0)]

    for time in (33, 66, 5_000, 10_000):
        cue.cue_time.notify.emit(time)
    sent = len(ola.sent)

    # Replay: the cue is still tracked, only its time goes back to the start
    for time in (0, 33, 66):
        cue.cue_time.notify.emit(time)

    assert tracker.cue is cue
    assert ola.sent[sent:] == [(EBU_CODE, 1, 0, 0, 0), (EBU_CODE, 1, 0, 0, 1)]
