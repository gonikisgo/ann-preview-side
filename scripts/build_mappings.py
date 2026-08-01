#!/usr/bin/env python3
"""Build the web-app mappings from the raw reannotation dump.

Input: new_annotations.jsonl — one JSON record per ImageNet val image:

    {"image_name": ..., "file_path": "<wnid>/<image_name>",
     "original_class": [<label>, ...], "bboxes": [...],
     "reannotated_labels": [...], "category": "S"|"M"|"N",
     "signed_category": ..., "has_uncertain_box": ...}

Outputs (both rewritten from scratch):

    data/label_to_images.json      label → {class_name, images: [...]}
    data/image_to_annotations.json image → [{label, class_name, bboxes}]

An image is listed under every label its reannotation assigned to it, and
carries only the boxes belonging to that label. Two synthetic labels cover
the images that no ImageNet class describes:

    -1  "Not sure"       image has at least one box marked uncertain
    -2  "No label (OOD)" nothing was boxed at all

The two mirror the annotator's two actions. "Not sure" boxes an object the
annotator could not place, so the image still has boxes; "None of ImageNet
classes" is a verdict on the whole image and leaves it empty. That makes the
groups disjoint — an image with an uncertain box is Not sure, never OOD.

Usage:  python3 scripts/build_mappings.py [path/to/new_annotations.jsonl]
"""

import json
import pathlib
import sys
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).parent.parent
DATA = ROOT / 'data'

DEFAULT_INPUT = DATA / 'new_annotations.jsonl'
CLEAN_NAMES = DATA / 'class_names_clean.txt'      # the only class naming the app shows

OUT_LABELS = DATA / 'label_to_images.json'
OUT_IMAGES = DATA / 'image_to_annotations.json'

UNCERTAIN_LABEL = -1
OOD_LABEL = -2
SPECIAL_NAMES = {
    UNCERTAIN_LABEL: 'Not sure (uncertain)',
    OOD_LABEL: 'No label (OOD)',
}

# Boolean box flags. Only kept when true — the app reads them with `|| false`,
# and dropping the false ones roughly halves the output size.
FLAGS = (
    'crowd_flag',
    'reflected_flag',
    'rendition_flag',
    'ocr_needed_flag',
    'uncertain_flag',
    'dominant_object',
)


def read_names(path):
    names = [line.rstrip('\n') for line in path.read_text(encoding='utf-8').splitlines()]
    if len(names) != 1000:
        sys.exit(f'{path} has {len(names)} names, expected 1000')
    return names


def clean_bbox(bbox):
    out = {'coordinates': bbox['coordinates'], 'labels': bbox['labels']}
    for flag in FLAGS:
        if bbox.get(flag):
            out[flag] = True
    return out


def main():
    src = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INPUT
    if not src.exists():
        sys.exit(f'Input not found: {src}\nUsage: build_mappings.py [new_annotations.jsonl]')

    clean_names = read_names(CLEAN_NAMES)

    records = [json.loads(line) for line in src.open(encoding='utf-8') if line.strip()]
    print(f'Read {len(records)} records from {src}')

    # wnid → label index. ImageNet indexes its classes by sorted wnid; the
    # records with a single original class let us verify that before relying
    # on it for the 26 wnids that only ever appear with an ambiguous pair.
    wnids = sorted({r['file_path'].split('/')[0] for r in records})
    if len(wnids) != 1000:
        sys.exit(f'Found {len(wnids)} wnids, expected 1000')
    wnid_to_label = {w: i for i, w in enumerate(wnids)}
    for r in records:
        if len(r['original_class']) == 1:
            wnid = r['file_path'].split('/')[0]
            if wnid_to_label[wnid] != r['original_class'][0]:
                sys.exit(f'wnid order mismatch: {wnid} → {wnid_to_label[wnid]} '
                         f'vs original_class {r["original_class"][0]}')

    by_label = defaultdict(list)
    stats = Counter()

    for r in records:
        image = r['image_name']
        wnid = r['file_path'].split('/')[0]
        orig_label = wnid_to_label[wnid]
        boxes = r.get('bboxes') or []
        labels = sorted(set(r.get('reannotated_labels') or []))
        positive = [l for l in labels if l >= 0]

        def entry(bboxes):
            e = {
                'image': image,
                'original_class': wnid,
                'original_class_name': clean_names[orig_label],
                'bboxes': [clean_bbox(b) for b in bboxes],
            }
            # Equi-class images carry both members of the pair as ground truth.
            if len(r['original_class']) > 1:
                e['original_labels'] = r['original_class']
            for key in ('category', 'signed_category'):
                if r.get(key):
                    e[key] = r[key]
            return e

        for label in positive:
            by_label[label].append(entry([b for b in boxes if label in b['labels']]))

        uncertain = [b for b in boxes if UNCERTAIN_LABEL in b['labels']]
        if uncertain:
            by_label[UNCERTAIN_LABEL].append(entry(uncertain))
            stats['images_with_uncertain_box'] += 1

        if not boxes:
            # "None of ImageNet classes": nothing worth boxing, so no labels either.
            if labels:
                sys.exit(f'{image} has labels {labels} but no boxes')
            by_label[OOD_LABEL].append(entry(boxes))
            stats['ood_images'] += 1

        stats['images'] += 1
        stats['labels_assigned'] += len(positive)
        stats['boxes'] += len(boxes)

    # Specials first, then 0…999 — matters only for readability of the file.
    label_to_images = {}
    for label in [OOD_LABEL, UNCERTAIN_LABEL] + list(range(1000)):
        images = sorted(by_label.get(label, []), key=lambda e: e['image'])
        label_to_images[str(label)] = {
            'class_name': SPECIAL_NAMES.get(label, clean_names[label] if label >= 0 else ''),
            'images': images,
        }

    # Inverse index: image → every label on it (positive ascending, specials last).
    image_to_annotations = defaultdict(list)
    order = list(range(1000)) + [UNCERTAIN_LABEL, OOD_LABEL]
    for label in order:
        entry = label_to_images[str(label)]
        for img_obj in entry['images']:
            image_to_annotations[img_obj['image']].append({
                'label': str(label),
                'class_name': entry['class_name'],
                'bboxes': img_obj['bboxes'],
            })

    with OUT_LABELS.open('w', encoding='utf-8') as f:
        json.dump(label_to_images, f, separators=(',', ':'))
    with OUT_IMAGES.open('w', encoding='utf-8') as f:
        json.dump(dict(image_to_annotations), f, separators=(',', ':'))

    empty = [l for l in range(1000) if not label_to_images[str(l)]['images']]
    print(f'  images                  {stats["images"]}')
    print(f'  boxes                   {stats["boxes"]}')
    print(f'  label assignments       {stats["labels_assigned"]}')
    print(f'  uncertain (-1) images   {stats["images_with_uncertain_box"]}')
    print(f'  OOD (-2) images         {stats["ood_images"]}')
    print(f'  classes with no images  {len(empty)}{" → " + str(empty[:10]) if empty else ""}')
    print(f'Wrote {OUT_LABELS} ({OUT_LABELS.stat().st_size / 1e6:.1f} MB)')
    print(f'Wrote {OUT_IMAGES} ({OUT_IMAGES.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
