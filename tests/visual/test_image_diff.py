import importlib.util
from pathlib import Path

from PIL import Image, ImageDraw

spec = importlib.util.spec_from_file_location(
    'visual_image_diff', Path(__file__).parents[2] / 'scripts/visual/image_diff.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def capture(root, name, record, header='Search'):
    image = Image.new('RGB', (200, 100), 'white')
    draw = ImageDraw.Draw(image)
    draw.text((10, 5), header, fill='black')
    draw.rectangle((5, 45, 195, 90), outline='black')
    draw.text((10, 55), record, fill='black')
    image.save(root / name)
    return {'image': name, 'viewport': {'width': 200, 'height': 100},
            'masks': [{'x': 10, 'y': 50, 'width': 180, 'height': 30}],
            'regions': [{'name': 'header', 'box': {'x': 0, 'y': 0, 'width': 200, 'height': 40}}]}


def test_record_only_difference_ignored_but_structure_retained(tmp_path):
    a = capture(tmp_path, 'a.png', 'Alice')
    b = capture(tmp_path, 'b.png', 'Different name')
    result = module.compare(tmp_path, a, b, 'diff.png')
    assert result['changedPixels'] == 0
    assert Image.open(tmp_path / a['image']).getpixel((5, 45)) == (0, 0, 0)


def test_changed_header_detected_and_original_preserved(tmp_path):
    a = capture(tmp_path, 'a.png', 'Alice')
    original = (tmp_path / 'a.png').read_bytes()
    b = capture(tmp_path, 'b.png', 'Bob', 'Find')
    assert module.compare(tmp_path, a, b, 'diff.png')['changedPixels'] > 0
    assert (tmp_path / 'a.png').read_bytes() == original
    assert module.regions(tmp_path, a)[0]['name'] == 'header'


def test_different_dimensions_are_not_a_match(tmp_path):
    a = capture(tmp_path, 'a.png', 'Alice')
    b = capture(tmp_path, 'b.png', 'Bob')
    Image.new('RGB', (150, 100), 'white').save(tmp_path / 'b.png')
    assert 'reason' in module.compare(tmp_path, a, b, 'diff.png')


def test_taller_page_is_a_change_not_a_match(tmp_path):
    a = capture(tmp_path, 'a.png', 'Alice')
    b = capture(tmp_path, 'b.png', 'Alice')
    image = Image.new('RGB', (200, 130), 'white')
    image.paste(Image.open(tmp_path / 'b.png'), (0, 0))
    image.save(tmp_path / 'b.png')
    result = module.compare(tmp_path, a, b, 'diff.png')
    assert result['sizes'] == {'before': [200, 100], 'after': [200, 130]}
    assert result['changedPixels'] >= 200 * 30
    assert Image.open(tmp_path / 'diff.png').size == (200, 130)


def test_unmasked_capture_keeps_original_file(tmp_path):
    a = capture(tmp_path, 'a.png', 'Alice')
    a['masks'] = []
    module.prepare(tmp_path, a)
    assert a['image'] == 'a.png'
    assert not (tmp_path / 'a-redacted.png').exists()
