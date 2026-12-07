"""Redact record-value rectangles, retain layout, and highlight pixel changes."""
import json
import sys
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw


def prepare(root, capture):
    if capture['image'].endswith('-redacted.png'):
        return Image.open(root / capture['image']).convert('RGB')
    image = Image.open(root / capture['image']).convert('RGB')
    scale = image.width / capture['viewport']['width']
    draw = ImageDraw.Draw(image)
    for r in capture.get('masks', []):
        if r['width'] > 0 and r['height'] > 0:
            draw.rectangle(tuple(round(v * scale) for v in (
                r['x'], r['y'], r['x'] + r['width'], r['y'] + r['height'])), fill='#e8ebef')
    capture['image'] = Path(capture['image']).stem + '-redacted.png'
    image.save(root / capture['image'])
    return image


def compare(root, left, right, filename):
    a, b = prepare(root, left), prepare(root, right)
    if a.size != b.size:
        return {'reason': 'Screenshot dimensions differ; pixel comparison is not comparable.'}
    delta = ImageChops.difference(a, b).convert('L')
    mask = delta.point(lambda p: 255 if p > 20 else 0)
    changed = sum(mask.histogram()[1:])
    overlay = b.copy()
    overlay.paste(Image.new('RGB', b.size, '#e11d48'), mask=mask)
    overlay.save(root / filename)
    return {'image': filename, 'changedPixels': changed,
            'fraction': changed / (a.width * a.height), 'threshold': 20}


def regions(root, capture):
    image = prepare(root, capture)
    scale = image.width / capture['viewport']['width']
    results = []
    for index, region in enumerate(capture.get('regions', [])):
        r = region['box']
        bounds = (max(0, round(r['x'] * scale)), max(0, round(r['y'] * scale)),
                  min(image.width, round((r['x'] + r['width']) * scale)),
                  min(image.height, round((r['y'] + r['height']) * scale)))
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            continue
        filename = f"{Path(capture['image']).stem}-region-{index}.png"
        image.crop(bounds).save(root / filename)
        results.append({'name': region['name'], 'image': filename})
    return results


if __name__ == '__main__':
    request = json.load(sys.stdin)
    root = Path(request['root'])
    if request.get('right'):
        print(json.dumps(compare(root, request['left'], request['right'], request['filename'])))
    else:
        prepare(root, request['left'])
        print(json.dumps({'image': request['left']['image'],
                          'regionImages': regions(root, request['left'])}))
