from domain.SpeakerSegment import SpeakerSegment
from service.SpeakerTimeline import SpeakerTimeline


def timeline(*frames):
    t = SpeakerTimeline()
    for start, end, speakers in frames:
        t.add(SpeakerSegment(start=start, end=end, speakers=speakers))
    return t


def test_majority_speaker_wins():
    t = timeline((0, 100, ["Anna"]), (100, 200, ["Anna"]), (200, 300, ["Ben"]))
    assert t.speaker(0, 300) == "Anna"


def test_votes_are_weighted_by_overlap():
    # Anna's frame lies mostly outside the segment, Ben's fully inside
    t = timeline((0, 100, ["Anna"]), (100, 160, ["Ben"]))
    assert t.speaker(80, 160) == "Ben"


def test_frames_outside_the_segment_do_not_count():
    t = timeline((0, 100, ["Anna"]), (100, 200, ["Ben"]))
    assert t.speaker(100, 200) == "Ben"


def test_no_labels_gives_none():
    assert timeline((0, 100, [])).speaker(0, 100) is None
    assert timeline().speaker(0, 100) is None


def test_overlapping_speakers_both_get_votes():
    t = timeline((0, 100, ["Anna", "Ben"]), (100, 150, ["Ben"]))
    assert t.speaker(0, 150) == "Ben"


def test_drop_before_keeps_a_frame_that_straddles_the_cut():
    t = timeline((0, 100, ["Anna"]), (100, 200, ["Ben"]))
    t.drop_before(150)
    assert [(f.start, f.end) for f in t.frames] == [(100, 200)]
