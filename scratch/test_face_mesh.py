import os
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import vision
from mediapipe.tasks import python as mp_python

# Face landmarks definitions
# Outer lip (21 points)
OUTER_LIP = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146, 61]
# Inner lip (21 points)
INNER_LIP = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95, 78]
# Sống mũi (Nose bridge line - 6 points from forehead to nose tip)
SONG_MUI = [168, 6, 197, 195, 5, 4]
# Lông mày trái (Viewer's left / anatomical right - 5 main arch points or 10 contour points)
LONG_MAY_TRAI = [70, 63, 105, 66, 107]
# Lông mày phải (Viewer's right / anatomical left - 5 main arch points or 10 contour points)
LONG_MAY_PHAI = [336, 296, 334, 293, 300]
# Mắt trái (Viewer's left / anatomical right - 16 contour points)
MAT_TRAI = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
# Mắt phải (Viewer's right / anatomical left - 16 contour points)
MAT_PHAI = [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]

base_options = mp_python.BaseOptions(model_asset_path='weights/face_landmarker.task')
options = vision.FaceLandmarkerOptions(base_options=base_options, num_faces=5)
detector = vision.FaceLandmarker.create_from_options(options)

print("FaceLandmarker initialized successfully.")
