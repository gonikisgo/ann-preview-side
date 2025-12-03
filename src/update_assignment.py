import sys
import json
import logging
import random
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional, Union
from collections import defaultdict
from dataclasses import dataclass
from dataclasses import field
from tqdm import tqdm
import pandas as pd
import numpy as np
from class_mapping import ClassDictionary
from collections import defaultdict

project_root = Path(__file__).parent.parent
sys.path.append(str(project_root))

from src.class_lookup_builder import ClassLookupBuilder
from config.settings import PROCESSED_DATA_DIR, DATA_DIR, PUBLIC_URL


@dataclass
class ImageAnnotation:
    """Data class to store image annotation information.

    `bboxes` is a mapping from reannotated label -> list of bounding box
    coordinates. Each bbox is a 4-tuple: (x_min, y_min, x_max, y_max).
    """
    image_name: str
    original_class: int
    reannotated_labels: Set[int] = field(default_factory=set)
    bboxes: Dict[int, List[Tuple[int, int, int, int]]] = field(default_factory=dict)
    annotator: str = ""
    file_path: Path = None


class AccuracyCalculator:
    """
    Calculator for Top-1 accuracy based on reannotated ImageNet labels.

    Categorizes images into groups:
    - N: images with none of the ImageNet labels (|α_i| = 0)
    - S: images with exactly one ImageNet label (|α_i| = 1)
      - S+: original label is correct
      - S-: original label is incorrect
    - M: images with more than one ImageNet label (|α_i| > 1)
      - M+: original label is in α_i
      - M-: original label is not in α_i
    """

    def __init__(self, 
                 processed_data_dir: Path, 
                 random_seed: int = 42):
        """
        Initialize the accuracy calculator.

        Args:
            processed_data_dir: Path to the processed data directory
            random_seed: Random seed for reproducible results
        """
        self.logger = logging.getLogger(__name__)
        self.processed_data_dir = Path(processed_data_dir)
        self.organized_by_class_dir = self.processed_data_dir / "organized_by_class"
        
        self.class_lookup = ClassLookupBuilder()
        self.class_lookup.build_lookup_from_json(Path(project_root) / "config" / "class_update_config.json")
        
        self.random_seed = random_seed
        self.class_dict = ClassDictionary()
        
        self.annotators_config = self._load_annotator_config()
        self.groups = None

        random.seed(self.random_seed)

    def _load_annotator_config(self):
        json_path = Path(project_root) / "config" / "annotator_selection_config.json"
        with open(json_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def load_annotations(self) -> List[ImageAnnotation]:
        """
        Load all annotations from the processed directory.

        Returns:
            List of ImageAnnotation objects
        """
        # Reset random seed to ensure reproducible results
        random.seed(self.random_seed)

        # Group annotations by image name
        annotations_by_image = defaultdict(list)

        # First, collect all JSON files to process
        all_json_files = []
        for class_dir in self.organized_by_class_dir.iterdir():
            if not class_dir.is_dir():
                continue
            all_json_files.extend(list(class_dir.glob("*.json")))

        self.logger.info(f"Found {len(all_json_files)} annotation files to process")

        # Process all JSON files with progress bar
        with tqdm(all_json_files, desc="Loading annotations", unit="files", disable=False) as pbar:
            for json_file in pbar:
                try:
                    # Skip annotations that end with _S or _M (specific cases to handle later)
                    if json_file.stem.endswith("_S") or json_file.stem.endswith("_M"):
                        self.logger.debug(f"Skipping annotation file (ends with _S or _M): {json_file.name}")
                        continue

                    with open(json_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)

                    image_name = data["image_name"]
                    original_class = data["class"]
                    annotator = data["annotator"]

                    # Extract reannotated labels and group bboxes by label
                    reannotated_labels = set()
                    bboxes_by_label: Dict[int, List[Tuple[int, int, int, int]]] = defaultdict(list)
                    if "annotation_data" in data and "bboxes" in data["annotation_data"]:
                        for bbox_json in data["annotation_data"]["bboxes"]:
                            coords = bbox_json.get("coordinates", [])
                            # Ensure we have four coordinates; cast to int
                            if isinstance(coords, (list, tuple)) and len(coords) == 4:
                                coords_tuple = (int(coords[0]), int(coords[1]),
                                                int(coords[2]), int(coords[3]))
                            else:
                                # Skip malformed bbox
                                continue

                            label = int(bbox_json.get("label", -1))

                            # Append coordinates under the label key
                            bboxes_by_label[label].append(coords_tuple)

                            # Collect reannotated label
                            reannotated_labels.add(label)

                    annotation = ImageAnnotation(
                        image_name=image_name,
                        original_class=original_class,
                        reannotated_labels=reannotated_labels,
                        bboxes=dict(bboxes_by_label),
                        annotator=annotator,
                        file_path=json_file
                    )

                    annotations_by_image[image_name].append(annotation)

                    # Update progress bar description with current file
                    pbar.set_postfix_str(f"Processing {image_name}")

                except Exception as e:
                    self.logger.error(f"Error loading {json_file}: {e}")

        selected_annotations = []
        filtered_count = 0
        print("Selecting annotations per image...")
        with tqdm(annotations_by_image.items(), desc="Selecting annotations", unit="images", disable=False) as pbar:
            for image_name, annotations in pbar:
                # Multiple annotations for same image
                selected = self._select_annotation(annotations)
                if selected:
                    selected_annotations.append(selected)
                    self.logger.debug(f"Selected {selected.annotator} for {image_name} "
                                      f"(had {len(annotations)} annotations)")

                # Update progress bar
                pbar.set_postfix_str(f"Selected: {len(selected_annotations)}")

        self.logger.info(f"Loaded {len(selected_annotations)} annotations")
        return selected_annotations

    def _select_annotation(self, annotations: List[ImageAnnotation]) -> Optional[ImageAnnotation]:
        """
        Select one annotation from multiple annotations for the same image.

        Args:
            annotations: List of annotations for the same image

        Returns:
            Selected annotation or None if no match found
        """

        # Look for specific annotator
        overrides = self.annotators_config.get("overrides", {})
        image_overrides = self.annotators_config.get("image_overrides", {})
        default = self.annotators_config.get("default_annotator")

        image_name = annotations[0].image_name
        original_class = str(annotations[0].original_class)

        # Check image-specific override first
        if image_name in image_overrides:
            strategy = image_overrides[image_name]
        else:
            strategy = overrides.get(original_class, default)

        for annotation in annotations:
            if annotation.annotator == strategy:
                return annotation

        # If annotator not found, log warning and return random
        if strategy != "random":
            self.logger.warning(f"Annotator '{strategy}' not found for {image_name}, "
                                f"using random selection from: {[a.annotator for a in annotations]}")
        return random.choice(annotations)

    def categorize_images(self, annotations: List[ImageAnnotation]) -> Dict[str, List[ImageAnnotation]]:
        """
        Categorize images into groups based on reannotated labels.

        Considers equivalent classes from class_update_config.json when determining
        if the original class is in the reannotated labels.

        Args:
            annotations: List of image annotations

        Returns:
            Dictionary with group names as keys and lists of annotations as values
        """
        groups = {
            "N": [],  # |α_i| = 0
            "S": [],  # |α_i| = 1
            "S+": [],  # |α_i| = 1 and original label is correct
            "S-": [],  # |α_i| = 1 and original label is incorrect
            "M": [],  # |α_i| > 1
            "M+": [],  # |α_i| > 1 and original label is in α_i
            "M-": [],  # |α_i| > 1 and original label is not in α_i
        }

        print("Categorizing images into groups...")
        with tqdm(annotations, desc="Categorizing images", unit="images", disable=False) as pbar:
            for annotation in pbar:
                num_labels = len(annotation.reannotated_labels)
                # Check if any reannotated label is equivalent to the original class
                original_in_reannotated = self._is_original_in_reannotated(annotation.original_class,
                                                                           annotation.reannotated_labels)

                if num_labels == 0:
                    # N group: no reannotated labels
                    groups["N"].append(annotation)
                    category = "N"
                elif num_labels == 1:
                    # Check if the single label is -1 (not sure box)
                    if -1 in annotation.reannotated_labels:
                        # Treat as N group (no valid labels)
                        groups["N"].append(annotation)
                        category = "N"
                    else:
                        # S group: exactly one reannotated label
                        groups["S"].append(annotation)
                        if original_in_reannotated:
                            groups["S+"].append(annotation)
                            category = "S+"
                        else:
                            groups["S-"].append(annotation)
                            category = "S-"
                else:
                    # M group: more than one reannotated label
                    # Check if all labels are -1 (only not sure boxes)
                    if annotation.reannotated_labels == {-1}:
                        # Treat as N group (no valid labels)
                        groups["N"].append(annotation)
                        category = "N"
                    else:
                        # Uncomment the following block in case of camera ready
                        if -1 in annotation.reannotated_labels and num_labels == 2:
                            # If there are only two labels and one is -1, treat as S group
                            groups["S"].append(annotation)
                            if original_in_reannotated:
                                groups["S+"].append(annotation)
                                category = "S+"
                            else:
                                groups["S-"].append(annotation)
                                category = "S-"
                            continue

                        groups["M"].append(annotation)
                        if original_in_reannotated:
                            groups["M+"].append(annotation)
                            category = "M+"
                        else:
                            groups["M-"].append(annotation)
                            category = "M-"

                # Update progress bar with current categorization
                pbar.set_postfix_str(
                    f"Last: {category} (N:{len(groups['N'])}, S:{len(groups['S'])}, M:{len(groups['M'])})")

        return groups
    
    def _is_original_in_reannotated(self, original_class: int, reannotated_labels: Set[int]) -> bool:
        """
        Check if the original class matches any reannotated label, considering equivalent classes.
        
        Args:
            original_class: The original ground truth class
            reannotated_labels: Set of reannotated class labels
            
        Returns:
            True if original class is equivalent to any reannotated label
        """
        for reannotated_class in reannotated_labels:
            if reannotated_class == -1:  # Skip "not sure" label
                continue
            if self.is_correct(original_class, reannotated_class):
                return True
        return False
    
    def is_correct(self, original_class: Union[int, List[int]], predicted_class: int) -> bool:
        if predicted_class == -1:
            return False  # Unknown prediction is always incorrect
        
        if isinstance(original_class, int):
            original_classes = [original_class]
        else:
            original_classes = original_class

        if self.class_lookup is not None:
            return self.class_lookup.is_in_equal_group_with_any(
                original_classes, predicted_class
            )
        else:
            print("!!! - - - No class lookup provided, using direct comparison.")
        return predicted_class in original_classes

    def create_class_groupings_and_save(self, save_dir=None):
        """
        Load annotations, categorize images, then build and save two mappings:

        - `classes_single.json`: mapping class -> list[image_name] for images in group S
        - `classes_multiple.json`: mapping class -> list[image_name] for ALL images

        Rules:
        - Ignore the `-1` label for class assignments
        - Images in `N` group (no valid labels) are assigned to artificial `-1` class
        - `S` images are included in both files: in `classes_single.json` under their
          single reannotated class, and in `classes_multiple.json` as well
        - `M` images are added to `classes_multiple.json` under each reannotated class
        """
        save_dir = Path(save_dir)
        save_dir.mkdir(parents=True, exist_ok=True)

        # Load and categorize
        annotations = self.load_annotations()
        groups = self.categorize_images(annotations)

        # Now store image entries as dicts with their bboxes for each class.
        # Each entry is: {"image_name": str, "bboxes": List[Tuple[int, int, int, int]]}
        classes_single: Dict[int, List[dict]] = defaultdict(list)
        classes_multiple: Dict[int, List[dict]] = defaultdict(list)

        # Build mappings
        for ann in annotations:
            img = ann.image_name
            # valid labels (ignore -1)
            labels = {l for l in ann.reannotated_labels if l != -1}

            # N group or no valid labels -> assign to artificial -1 class (no bboxes)
            if ann in groups.get("N", []) or len(labels) == 0:
                classes_multiple[-1].append({"image_name": img, "bboxes": []})
                continue

            # Single-label images go into classes_single (store bboxes for that class)
            if len(labels) == 1:
                cls = next(iter(labels))
                bboxes_for_cls = ann.bboxes.get(cls, [])
                classes_single[cls].append({"image_name": img, "bboxes": bboxes_for_cls})

            # For multiple mapping include any valid label (covers S and M)
            for cls in labels:
                bboxes_for_cls = ann.bboxes.get(cls, [])
                classes_multiple[cls].append({"image_name": img, "bboxes": bboxes_for_cls})

        # Deduplicate and sort image lists, and convert keys to strings
        # Keys are emitted in numeric-sorted order for stable output
        def _prepare(d: Dict[int, List[dict]]) -> Dict[str, List[dict]]:
            prepared: List[Dict[str, Union[str, List[dict]]]] = []
            for k in sorted(d.keys()):
                # d[k] is a list of dicts: {"image_name": ..., "bboxes": [...]}
                # Deduplicate by image_name and merge bboxes for stability
                merged: Dict[str, List[Tuple[int, int, int, int]]] = {}
                for entry in d[k]:
                    name = entry.get("image_name")
                    bboxes = entry.get("bboxes", []) or []
                    if name not in merged:
                        merged[name] = []
                    # extend with bboxes (convert to lists if tuples)
                    for bb in bboxes:
                        merged[name].append([int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3])])

                # sort image names for stable output
                imgs_sorted = sorted(merged.keys())

                img_paths: List[dict] = []
                for img in imgs_sorted:
                    url = f"{PUBLIC_URL}/{self.class_dict.get_class_1k_r(self.class_dict.get_val_img_class(img))}/{img}"
                    img_paths.append({"image": url, "bboxes": merged[img]})

                cls_name = self.class_dict.get_class_name(k) if k != -1 else "no_valid_label"

                record = {
                    "label": str(k),
                    "class_name": cls_name,
                    "images": img_paths,
                }
                prepared.append(record)
            return prepared


        def _merge_across_equal_groups(mapping: Dict[int, List[dict]]) -> Dict[int, List[dict]]:
            merged: Dict[int, List[dict]] = {}

            # Build connected equal-class groups using the class lookup
            equal_groups: List[Set[int]] = []
            if self.class_lookup is not None:
                equal_groups = self.class_lookup.get_equal_groups()

            # For each group, combine entries from all member classes
            for group in equal_groups:
                combined_by_name: Dict[str, List[Tuple[int, int, int, int]]] = {}
                for member in group:
                    for entry in mapping.get(member, []):
                        name = entry.get("image_name")
                        bboxes = entry.get("bboxes", []) or []
                        if name not in combined_by_name:
                            combined_by_name[name] = []
                        for bb in bboxes:
                            combined_by_name[name].append(tuple(bb))

                # Convert combined_by_name back into list of dicts
                combined_list: List[dict] = []
                for name, bboxes in combined_by_name.items():
                    # Normalize bboxes to list of 4-ints
                    normalized = [[int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3])] for bb in bboxes]
                    combined_list.append({"image_name": name, "bboxes": normalized})

                # Assign the same combined list to all members of the group
                for member in group:
                    merged[member] = list(combined_list)

            # For classes not part of any equal group, copy as-is
            all_grouped = set().union(*equal_groups) if equal_groups else set()
            for k, v in mapping.items():
                if k not in all_grouped:
                    merged[k] = list(v)

            return merged

        # Apply merging for both single and multiple mappings
        classes_single_merged = _merge_across_equal_groups(classes_single)
        classes_multiple_merged = _merge_across_equal_groups(classes_multiple)

        single_json = _prepare(classes_single_merged)
        multiple_json = _prepare(classes_multiple_merged)
        print(f"Length of single_json: {len(single_json)}, Length of multiple_json: {len(multiple_json)}")
        num_single_images = sum(len(rec["images"]) for rec in single_json)
        unique_multiple_images = set()
        for rec in multiple_json:
            for img_rec in rec["images"]:
                unique_multiple_images.add(img_rec["image"])
        num_multiple_images = sum(len(rec["images"]) for rec in multiple_json)
        print(f"Number of images in single_json: {num_single_images}, in multiple_json: {num_multiple_images}")
        print(f"Number of unique images in multiple_json: {len(unique_multiple_images)}")

        single_path = save_dir / "classes_single.json"
        multiple_path = save_dir / "classes_multiple.json"

        with open(single_path, 'w', encoding='utf-8') as f:
            json.dump(single_json, f, indent=2, ensure_ascii=False)

        with open(multiple_path, 'w', encoding='utf-8') as f:
            json.dump(multiple_json, f, indent=2, ensure_ascii=False)

        self.logger.info(f"Saved class groupings: {single_path} and {multiple_path}")


if __name__ == "__main__":
    calculator = AccuracyCalculator(processed_data_dir=PROCESSED_DATA_DIR)
    calculator.create_class_groupings_and_save(save_dir=DATA_DIR)
        