from framing.layout_policy import ContextSignals, choose_layout
from framing.s7_camera import plan_camera_stack_shot
from framing.s10_qa import compute_m1_face_margin


def test_brief_second_subject_does_not_lock_conversation():
    signals = ContextSignals(True, 9, .04, .03, 2, .04,
                             distinct_identities_count=2, coexistence_fraction=.1)
    assert choose_layout('auto', 'top', 'podcast', signals).mode != 'conversation'
    signals = ContextSignals(True, 9, .04, .03, 2, .04,
                             distinct_identities_count=2, coexistence_fraction=.5)
    assert choose_layout('auto', 'top', 'podcast', signals).mode == 'conversation'


def test_stack_does_not_interpolate_absent_speaker_across_shots():
    one = [{'t': t, 'box': [100, 100, 80, 100]} for t in (0, 1, 2, 3, 4)]
    two = [{'t': t, 'box': [700, 100, 80, 100]} for t in (0, 1, 3, 4)]
    plan = plan_camera_stack_shot(one, two, 0, 41, 10, 1000, 600, {}, True)
    assert plan[20]['single_fallback'] == 'P1'
    assert plan[10]['single_fallback'] is None
    assert plan[10]['panels'][0]['crop'] != plan[10]['panels'][1]['crop']


def test_face_margin_uses_width_and_height():
    frame = {'state': 'SINGLE', 'crop': {'x1': 100, 'y1': 50, 'w': 200, 'h': 200},
             'faces': [[250, 100, 80, 80]]}
    assert compute_m1_face_margin([frame], 0) == 0
