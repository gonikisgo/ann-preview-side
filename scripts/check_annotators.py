#!/usr/bin/env python3
# NOTE: the 'annotator' field was removed from data/label_to_images.json for anonymization.
# This script needs to be updated before running — it will fail or produce incorrect results.
"""Verify annotators in data files and check their usage in frontend/build scripts."""

import json
import re
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).parent.parent
DATA = ROOT / 'data'
SCRIPTS_DIR = ROOT / 'scripts'
ASSETS_DIR = ROOT / 'assets'

LABEL_TO_IMAGES = DATA / 'label_to_images.json'
IMAGE_TO_ANNOTATIONS = DATA / 'image_to_annotations.json'

SCRIPT_FILES = [
    ASSETS_DIR / 'script.js',
    SCRIPTS_DIR / 'build_image_index.py',
    SCRIPTS_DIR / 'build_image_index.js',
    SCRIPTS_DIR / 'check_classes.py',
    SCRIPTS_DIR / 'update_label_names.py',
    ROOT / 'index.html',
]


def sep(title=''):
    print(f"\n{'='*60}")
    if title:
        print(f"  {title}")
        print('='*60)


# ── 1. label_to_images.json ──────────────────────────────────────
sep('1. Annotators in label_to_images.json')

with open(LABEL_TO_IMAGES) as f:
    label_data = json.load(f)

annotator_counter = Counter()
images_missing_annotator = 0
images_with_bboxes = 0
images_total = 0

for label, entry in label_data.items():
    for img in entry.get('images', []):
        images_total += 1
        ann = img.get('annotator')
        if ann:
            annotator_counter[ann] += 1
        else:
            images_missing_annotator += 1
        if img.get('bboxes'):
            images_with_bboxes += 1

print(f"Total image entries : {images_total}")
print(f"Unique annotators   : {len(annotator_counter)}")
print(f"Missing annotator   : {images_missing_annotator}")
print(f"Entries with bboxes : {images_with_bboxes}  ← note: bboxes field in label_to_images")
print()
print(f"{'Annotator':<30} {'Count':>8}  {'% of total':>10}")
print('-' * 52)
for name, count in annotator_counter.most_common():
    print(f"{name:<30} {count:>8}  {count/images_total*100:>9.1f}%")


# ── 2. image_to_annotations.json ────────────────────────────────
sep('2. Annotators in image_to_annotations.json')

with open(IMAGE_TO_ANNOTATIONS) as f:
    img_data = json.load(f)

ann_counter_i2a = Counter()
has_annotator_field = False
for img_name, annotations in img_data.items():
    for ann in annotations:
        if 'annotator' in ann:
            has_annotator_field = True
            ann_counter_i2a[ann['annotator']] += 1

if has_annotator_field:
    print("'annotator' field IS present in image_to_annotations.json")
    print(f"Unique annotators: {len(ann_counter_i2a)}")
    for name, count in ann_counter_i2a.most_common():
        print(f"  {name:<30} {count:>8}")
else:
    print("'annotator' field is NOT present in image_to_annotations.json")
    print("  (build scripts invert label_to_images but drop the annotator field)")


# ── 3. Cross-check: annotators consistent between files? ─────────
sep('3. Cross-check: annotator presence per image')

# build image→annotator map from label_to_images
img_to_annotator = {}
for label, entry in label_data.items():
    for img in entry.get('images', []):
        name = img.get('image')
        if name and img.get('annotator'):
            img_to_annotator[name] = img['annotator']

print(f"Images with annotator in label_to_images : {len(img_to_annotator)}")
print(f"Total images in image_to_annotations     : {len(img_data)}")

in_l2i_not_i2a = set(img_to_annotator) - set(img_data)
in_i2a_not_l2i = set(img_data) - set(img_to_annotator)
print(f"In label_to_images but not image_to_annotations : {len(in_l2i_not_i2a)}")
print(f"In image_to_annotations but not label_to_images  : {len(in_i2a_not_l2i)}")
if in_l2i_not_i2a:
    print("  Sample:", list(in_l2i_not_i2a)[:5])
if in_i2a_not_l2i:
    print("  Sample:", list(in_i2a_not_l2i)[:5])


# ── 4. Script file usage ─────────────────────────────────────────
sep('4. "annotator" references in script files')

PATTERN = re.compile(r'annotator', re.IGNORECASE)

for path in SCRIPT_FILES:
    if not path.exists():
        print(f"  [missing] {path.relative_to(ROOT)}")
        continue
    lines = path.read_text().splitlines()
    hits = [(i + 1, line.strip()) for i, line in enumerate(lines) if PATTERN.search(line)]
    if hits:
        print(f"\n  {path.relative_to(ROOT)}  ({len(hits)} hit{'s' if len(hits)!=1 else ''})")
        for lineno, text in hits:
            print(f"    L{lineno:<5} {text}")
    else:
        print(f"  {path.relative_to(ROOT)}  — no references")


# ── 5. Mismatch: script.js uses imgObj.bboxes but … ─────────────
sep('5. Field availability check (data vs script.js expectations)')

# Does label_to_images have bboxes on image objects?
l2i_has_bboxes = any(
    'bboxes' in img
    for entry in label_data.values()
    for img in entry.get('images', [])
)

# Does image_to_annotations have bboxes?
i2a_has_bboxes = any(
    'bboxes' in ann
    for anns in img_data.values()
    for ann in anns
)

print("script.js loads: label_to_images.json")
print(f"  imgObj.annotator  → {'PRESENT' if annotator_counter else 'MISSING'} in label_to_images.json")
print(f"  imgObj.bboxes     → {'present' if l2i_has_bboxes else 'MISSING'} in label_to_images.json"
      f"  ← script.js references this!")
print()
print("image_to_annotations.json (loaded by image detail pages / build only):")
print(f"  annotator field   → {'present' if has_annotator_field else 'MISSING'}")
print(f"  bboxes field      → {'present' if i2a_has_bboxes else 'missing'}")

sep('Done')
