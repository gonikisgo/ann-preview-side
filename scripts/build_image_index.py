#!/usr/bin/env python3
"""Convert label_to_images.json to its inverse: image_to_annotations.json.

Both files are normally produced together by build_mappings.py straight from
new_annotations.jsonl; this stays around for rebuilding the index on its own.
"""

import json
import pathlib

ROOT   = pathlib.Path(__file__).parent.parent
INPUT  = ROOT / 'data' / 'label_to_images.json'
OUTPUT = ROOT / 'data' / 'image_to_annotations.json'

with open(INPUT, encoding='utf-8') as f:
    label_data = json.load(f)

# image filename → [{label, class_name, bboxes}]
index = {}

for label, entry in label_data.items():
    for img_obj in entry.get('images') or []:
        if not img_obj or not img_obj.get('image'):
            continue
        filename = img_obj['image']
        if filename not in index:
            index[filename] = []
        index[filename].append({
            'label':      label,
            'class_name': entry.get('class_name') or '',
            'bboxes':     img_obj.get('bboxes') or [],
        })

with open(OUTPUT, 'w', encoding='utf-8') as f:
    json.dump(index, f, separators=(',', ':'))

print(f'Written {len(index)} image entries to {OUTPUT}')
