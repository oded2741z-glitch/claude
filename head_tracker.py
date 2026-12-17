import cv2

ACCENT = (0, 102, 255)
WHITE = (255, 255, 255)
BAR = (18, 18, 18)
WINDOW = "Head Tracker"
REDETECT_EVERY = 10


def largest_face(faces):
    return max(faces, key=lambda f: f[2] * f[3])


def detect(gray, frontal, profile):
    params = dict(scaleFactor=1.1, minNeighbors=6, minSize=(80, 80))
    faces = list(frontal.detectMultiScale(gray, **params))
    faces += list(profile.detectMultiScale(gray, **params))
    width = gray.shape[1]
    for x, y, w, h in profile.detectMultiScale(cv2.flip(gray, 1), **params):
        faces.append((width - x - w, y, w, h))
    if not faces:
        return None
    return tuple(int(v) for v in largest_face(faces))


def direction(cx, cy, center, size):
    dx = cx - center[0]
    dy = cy - center[1]
    limit = size * 0.15
    if abs(dx) < limit and abs(dy) < limit:
        return "Center"
    if abs(dx) >= abs(dy):
        return "Left" if dx < 0 else "Right"
    return "Up" if dy < 0 else "Down"


def main():
    frontal = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    profile = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Camera not found")
        return

    tracker = None
    center = None
    smooth = None
    frame_count = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        gray = cv2.equalizeHist(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))

        box = None
        if tracker is None or frame_count % REDETECT_EVERY == 0:
            found = detect(gray, frontal, profile)
            if found is not None:
                tracker = cv2.TrackerCSRT_create()
                tracker.init(frame, found)
                box = found
        if box is None and tracker is not None:
            tracked, result = tracker.update(frame)
            if tracked:
                box = tuple(int(v) for v in result)
            else:
                tracker = None
        frame_count += 1

        label = "No face"
        if box is not None:
            x, y, w, h = box
            cx, cy = x + w / 2, y + h / 2
            if smooth is None:
                smooth = (cx, cy)
            else:
                smooth = (smooth[0] * 0.7 + cx * 0.3, smooth[1] * 0.7 + cy * 0.3)
            if center is None:
                center = smooth
            label = direction(smooth[0], smooth[1], center, w)
            cv2.rectangle(frame, (x, y), (x + w, y + h), ACCENT, 2)
            cv2.circle(frame, (int(smooth[0]), int(smooth[1])), 4, ACCENT, -1)
            cv2.circle(frame, (int(center[0]), int(center[1])), 4, WHITE, 1)

        cv2.rectangle(frame, (0, 0), (frame.shape[1], 40), BAR, -1)
        cv2.putText(frame, label, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, ACCENT, 2)
        cv2.putText(frame, "Q: Quit", (frame.shape[1] - 110, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, WHITE, 1)

        cv2.imshow(WINDOW, frame)
        if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
