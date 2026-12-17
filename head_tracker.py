import cv2

ACCENT = (0, 102, 255)
WHITE = (255, 255, 255)
BAR = (18, 18, 18)
WINDOW = "Head Tracker"


def largest_face(faces):
    return max(faces, key=lambda f: f[2] * f[3])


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
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Camera not found")
        return

    center = None
    smooth = None

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(80, 80))

        label = "No face"
        if len(faces) > 0:
            x, y, w, h = largest_face(faces)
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
