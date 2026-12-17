import cv2

ACCENT = (0, 102, 255)
WHITE = (255, 255, 255)
BAR = (18, 18, 18)
WINDOW = "Head Tracker"
BRIGHTNESS = 220
MIN_AREA = 3
PAD = 10


def find_led(gray):
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, mask = cv2.threshold(blurred, BRIGHTNESS, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = [c for c in contours if cv2.contourArea(c) >= MIN_AREA]
    if not contours:
        return None
    return cv2.boundingRect(max(contours, key=cv2.contourArea))


def direction(cx, cy, center, limit):
    dx = cx - center[0]
    dy = cy - center[1]
    if abs(dx) < limit and abs(dy) < limit:
        return "Center"
    if abs(dx) >= abs(dy):
        return "Left" if dx < 0 else "Right"
    return "Up" if dy < 0 else "Down"


def main():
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
        limit = frame.shape[1] * 0.05

        label = "No LED"
        box = find_led(gray)
        if box is not None:
            x, y, w, h = box
            cx, cy = x + w / 2, y + h / 2
            if smooth is None:
                smooth = (cx, cy)
            else:
                smooth = (smooth[0] * 0.7 + cx * 0.3, smooth[1] * 0.7 + cy * 0.3)
            if center is None:
                center = smooth
            label = direction(smooth[0], smooth[1], center, limit)
            cv2.rectangle(frame, (x - PAD, y - PAD), (x + w + PAD, y + h + PAD), ACCENT, 2)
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
