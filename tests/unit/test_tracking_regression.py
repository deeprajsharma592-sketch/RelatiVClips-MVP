import numpy as np
from framing.s3_faces import optical_flow_delta
from framing.run import _face_to_output


def test_opencv_flow_returns_scalar_coordinates_and_ignores_invalid_points():
    points = np.zeros((5, 1, 2), dtype=np.float32)
    moved = points + [3, -2]
    moved[-1] = [900, 900]
    delta = optical_flow_delta(points, moved, np.array([[1], [1], [1], [1], [0]]))
    assert float(delta[0]) == 3
    assert float(delta[1]) == -2


def test_caption_face_mapping_uses_crop_corner_coordinates():
    box = [150, 80, 20, 30]
    assert _face_to_output(box, [100, 50, 300, 250], 200, 200) == \
        _face_to_output(box, {"x1": 100, "y1": 50, "w": 200, "h": 200}, 200, 200)
