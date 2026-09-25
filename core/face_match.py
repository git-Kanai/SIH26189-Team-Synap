"""
Face matching, template implementation.

Given two photographs, this answers one question: do they show the same
person? It does not merge anything itself. Like every proposal in
`core/resolution.py`, a face match is a suggestion for a human to accept or
reject, never an automatic identification.

Mechanism: a pretrained detector finds the face and its landmarks, aligns
it, and a recognition network trained with ArcFace loss turns the aligned
face into a 512-dimensional embedding: a vector positioned so that two
photos of the same person land close together and two different people land
far apart, regardless of whether either person was in the model's training
data. Comparing two photos is then just a distance between two vectors.

This is a template: the detector/embedding model (insightface's `buffalo_l`)
and the match threshold below are defaults from the model's own publishers,
not calibrated against this project's own data, exactly like the hand-set
priors in `core/resolution.py` are flagged as priors rather than as measured
probabilities. Treat MATCH_THRESHOLD as a starting point to tune, not a
proven cutoff.
"""

import numpy as np

_APP = None


class FaceMatchError(Exception):
    """Raised when a photo can't be turned into a face embedding: no face
    found, or the file can't be read as an image."""


# Cosine similarity between two `buffalo_l` embeddings. Above this, treat the
# pair as a candidate match worth a human's attention; below it, not. This is
# the model publisher's rule-of-thumb operating point, not a value fitted to
# this project's own photos.
MATCH_THRESHOLD = 0.36


def _get_app():
    """Lazily loads the detector + recognition model, once per process. The
    first call downloads the model weights (~300MB) if they aren't already
    cached locally."""
    global _APP
    if _APP is None:
        import insightface
        app = insightface.app.FaceAnalysis(name="buffalo_l")
        app.prepare(ctx_id=-1)  # CPU; this project's case files are tiny
        _APP = app
    return _APP


def embed_face(image_path):
    """Returns the 512-d embedding of the most prominent face in the image,
    as a plain list of floats (JSON-serialisable, so a caller can cache it
    the same way photos.json caches a path rather than image bytes).

    Raises FaceMatchError if the image can't be read or contains no
    detectable face.
    """
    import cv2

    img = cv2.imread(image_path)
    if img is None:
        raise FaceMatchError(f"Could not read image: {image_path}")

    faces = _get_app().get(img)
    if not faces:
        raise FaceMatchError(f"No face detected in: {image_path}")

    # If more than one face is in frame, take the largest bounding box:
    # the person the photo is actually of, not someone in the background.
    def _area(face):
        x1, y1, x2, y2 = face.bbox
        return (x2 - x1) * (y2 - y1)

    best = max(faces, key=_area)
    return best.normed_embedding.tolist()


def compare_embeddings(embedding_a, embedding_b):
    """Cosine similarity between two embeddings, in [-1, 1]. `buffalo_l`
    embeddings are already L2-normalised, so this is a plain dot product."""
    a = np.asarray(embedding_a, dtype=np.float64)
    b = np.asarray(embedding_b, dtype=np.float64)
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def is_match(embedding_a, embedding_b, threshold=MATCH_THRESHOLD):
    """Returns (is_match: bool, similarity: float). A convenience wrapper.
    The caller still decides what to do with a match; nothing here merges
    an identity on its own."""
    similarity = compare_embeddings(embedding_a, embedding_b)
    return similarity >= threshold, similarity


def compare_photos(path_a, path_b, threshold=MATCH_THRESHOLD):
    """End-to-end convenience: two image paths in, (is_match, similarity)
    out. Raises FaceMatchError if either photo has no detectable face."""
    return is_match(embed_face(path_a), embed_face(path_b), threshold)


if __name__ == "__main__":
    # Minimal demo: `python core/face_match.py photo_a.jpg photo_b.jpg`
    #
    # `--plain` prints one machine-readable line and skips the interactive
    # prompt. Used by dialogs.FaceCompareDialog, which shells out to this
    # script as a *subprocess* rather than importing insightface in-process.
    # That's not a style choice: importing insightface after a QApplication
    # already exists segfaults on this machine (reproduced, exit code 139,
    # every time), almost certainly a native-library conflict between Qt's
    # and onnxruntime/opencv's bundled DLLs. Running the model in its own
    # process, with no Qt ever loaded there, sidesteps the conflict rather
    # than depending on import order, which is the fragile fix.
    import sys

    args = [a for a in sys.argv[1:] if a != "--plain"]
    plain = "--plain" in sys.argv
    if len(args) != 2:
        print("Usage: python core/face_match.py <photo_a> <photo_b> [--plain]")
        raise SystemExit(1)

    path_a, path_b = args
    try:
        matched, similarity = compare_photos(path_a, path_b)
    except FaceMatchError as exc:
        if plain:
            print(f"ERROR {exc}")
        else:
            print(f"Could not compare: {exc}")
        raise SystemExit(1)

    if plain:
        print(f"{'MATCH' if matched else 'NOMATCH'} {similarity:.4f}")
        raise SystemExit(0)

    print(f"Similarity: {similarity:.3f}  (threshold {MATCH_THRESHOLD})")
    if matched:
        answer = input("MATCH — merge these two identities? (y/n) ")
        if answer.strip().lower().startswith("y"):
            print("Marked for merge — hand this to the analyst's review queue.")
        else:
            print("Not merged.")
    else:
        print("No match.")
