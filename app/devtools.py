"""Developer-only data: the expression preview. Never served unless SEVEN_DAYS_DEV=1 is set on the server."""
import os

from . import assets as A, emotion_map as EM


def enabled():
    return os.getenv("SEVEN_DAYS_DEV", "").strip().lower() in ("1", "true", "yes")


def expressions():
    """Every expression with its audit notes, the labels and events that select it, its gate and fallback."""
    labels = {}
    for label, (polarity, family, faces, feeling) in EM.LABELS.items():
        for level, face in zip(EM.LEVELS, faces):
            labels.setdefault(face, []).append(f"{label} ({level})")
    events = {}
    for key, (label, level) in EM.EVENT_EMOTION.items():
        for face in set(EM.LABELS[label][2]) if level is None else {EM.raw_face(label, level)}:
            events.setdefault(face, []).append(key)
    out = []
    for face, (shows, means, level, use, avoid, fallback, delivery) in EM.FACES.items():
        out.append({
            "id": face, "image": A.image(f"expression.{face}"), "shows": shows, "means": means, "intensity": level,
            "use": use, "avoid": avoid, "fallback": fallback, "delivery": delivery,
            "labels": labels.get(face, []), "events": sorted(events.get(face, [])),
            "gated": face in EM.HORROR, "softens_to": EM.HORROR.get(face), "breaks_pose": face in EM.POSE_BREAKING,
        })
    backgrounds = [A.image(i, fallback=None) for i in A.ids("background")]
    return {"expressions": out, "backgrounds": [b for b in backgrounds if b]}
