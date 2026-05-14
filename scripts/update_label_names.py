"""
Update class_name in label_to_images.json using clean names from imagenet-classes package.
Also exports data/imagenet_clean_names.json (array of 1000 names indexed 0-999).
"""
import json, os
from class_mapping import ClassDictionary

cd = ClassDictionary()
base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Build clean names array (indices 0-999)
clean_names = [cd.get_custom_class_name(i) for i in range(1000)]

# Export for the HTML table
out_names = os.path.join(base, 'data', 'imagenet_clean_names.json')
with open(out_names, 'w', encoding='utf-8') as f:
    json.dump(clean_names, f, ensure_ascii=False)
print(f"Wrote {out_names}")

# Update label_to_images.json
lti_path = os.path.join(base, 'data', 'label_to_images.json')
with open(lti_path, 'r', encoding='utf-8') as f:
    data = json.load(f)

updated = 0
for label_str, entry in data.items():
    try:
        idx = int(label_str)
        if 0 <= idx <= 999:
            new_name = clean_names[idx]
            if new_name and entry.get('class_name') != new_name:
                entry['class_name'] = new_name
                updated += 1
    except ValueError:
        pass  # skip non-integer labels like -1, -2

with open(lti_path, 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
print(f"Updated {updated} class_name entries in {lti_path}")

# Verify
print("Sample check:")
for k in ['0', '1', '388', '999']:
    print(f"  label {k}: {data[k]['class_name']}")
