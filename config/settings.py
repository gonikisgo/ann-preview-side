"""
Configuration settings.
"""

import os
from pathlib import Path

# Project root directory
PROJECT_ROOT = Path(__file__).parent.parent

# Data directories
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DATA_DIR = DATA_DIR

PUBLIC_URL = "https://pub-08af02dcf9a74f79aa2af9c163360c90.r2.dev"
