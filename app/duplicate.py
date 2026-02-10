from PIL import Image
import imagehash

def compute_phash(image_path: str) -> str:
    img = Image.open(image_path).convert("RGB")
    h = imagehash.phash(img)
    return str(h)

def hamming_distance(hash_a: str, hash_b: str) -> int:
    a = imagehash.hex_to_hash(hash_a)
    b = imagehash.hex_to_hash(hash_b)
    return (a - b)

def is_duplicate(hash_a: str, hash_b: str, threshold: int = 6) -> bool:
    return hamming_distance(hash_a, hash_b) <= threshold
