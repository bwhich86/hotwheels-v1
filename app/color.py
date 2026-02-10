from PIL import Image
import numpy as np

COLOR_BINS = {
    "black":   np.array([0, 0, 0]),
    "white":   np.array([255, 255, 255]),
    "silver":  np.array([192, 192, 192]),
    "gray":    np.array([128, 128, 128]),
    "red":     np.array([220, 30, 30]),
    "orange":  np.array([245, 140, 20]),
    "yellow":  np.array([245, 220, 40]),
    "green":   np.array([40, 170, 70]),
    "blue":    np.array([30, 100, 220]),
    "purple":  np.array([130, 60, 170]),
    "brown":   np.array([120, 80, 50]),
    "pink":    np.array([240, 120, 180]),
}

def suggest_color(image_path: str) -> str | None:
    img = Image.open(image_path).convert("RGB")
    img = img.resize((128, 128))
    arr = np.asarray(img).reshape(-1, 3).astype(np.float32)

    brightness = arr.mean(axis=1)
    arr = arr[(brightness > 20) & (brightness < 245)]
    if arr.size == 0:
        return None

    mean_rgb = arr.mean(axis=0)

    best_name = None
    best_dist = 1e9
    for name, ref in COLOR_BINS.items():
        d = np.linalg.norm(mean_rgb - ref)
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name
