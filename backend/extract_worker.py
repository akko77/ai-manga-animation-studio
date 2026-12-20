"""Run using the extractor's interpreter. Input is an already oriented RGB page."""
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path.cwd() / "src"))
from image_processing.panel import generate_panel_blocks, is_blank_page

image = cv2.imdecode(np.fromfile(sys.argv[1], dtype=np.uint8), cv2.IMREAD_COLOR)
height, width = image.shape[:2]
regions = []
for crop in generate_panel_blocks(image, fallback=True, split_joint_panels=True):
    # In BOUNDING mode the extractor returns array views, including its fallback.
    if not np.shares_memory(image, crop) or crop.strides != image.strides:
        raise ValueError("Extractor must return direct bounding views")
    dy, offset = divmod(crop.ctypes.data - image.ctypes.data, image.strides[0])
    dx = offset // image.strides[1]
    h, w = crop.shape[:2]
    regions.append([dx / width, dy / height, (dx+w) / width, (dy+h) / height])
if sys.argv[2:3] == ["ltr"]:
    from image_processing.panel import reading_order_indices
    # Mirror only the horizontal sort key, never the image or crop coordinates.
    order = reading_order_indices([(-x*width, y*height, (r-x)*width, (b-y)*height)
                                   for x,y,r,b in regions])
    regions = [regions[i] for i in order]
if not regions and not is_blank_page(image):
    regions.append([0, 0, 1, 1])
print(json.dumps(regions))
