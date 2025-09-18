import os
import cv2
import mediapipe as mp
import pyautogui
import time
import math
import webbrowser
import subprocess
import keyboard
import socketio

os.environ['TF_CPP_MIN_LOG_LEVEL'] = '2'
pyautogui.FAILSAFE = False

# Mediapipe setup
mp_hands = mp.solutions.hands
hands = mp_hands.Hands(max_num_hands=1, min_detection_confidence=0.7, min_tracking_confidence=0.7)
mp_draw = mp.solutions.drawing_utils

# Screen dimensions
screen_w, screen_h = pyautogui.size()

# SocketIO connection
sio = socketio.Client()
try:
    sio.connect('http://localhost:5000')
    print("✅ Connected to Flask dashboard.")
except Exception as e:
    print("❌ Could not connect to Flask dashboard:", e)

# Variables
click_down = False
drag_mode = False
gesture_start_time = None
prev_y = None
last_zoom_time = 0
last_url_time = 0
last_file_time = 0
cooldown = 2

# Performance tracking
total_frames = 0
hand_detected_frames = 0
gesture_attempts = 0
gesture_correct = 0
start_time = time.time()

# Paths
file_path = "C:\\Users\\Public\\Documents\\example.pdf"
url = "http://localhost:5000"
margin = 0.2

# Cursor lock during click gestures
static_cursor = None
lock_cursor = False
lock_start_time = 0
click_hold_threshold = 0.2  # seconds

def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)

def is_up(tip, lower, lm):
    return lm[tip].y < lm[lower].y

cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("❌ ERROR: Cannot open webcam.")
    exit()

while True:
    if keyboard.is_pressed('esc'):
        print("🛑 ESC pressed. Exiting.")
        break

    ret, frame = cap.read()
    if not ret:
        print("❌ ERROR: Webcam frame error.")
        break

    total_frames += 1
    frame = cv2.flip(frame, 1)
    h, w, _ = frame.shape
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    result = hands.process(rgb)

    if result.multi_hand_landmarks:
        hand_detected_frames += 1

        for hand_landmarks in result.multi_hand_landmarks:
            mp_draw.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)
            lm = hand_landmarks.landmark

            raw_x, raw_y = lm[8].x, lm[8].y
            clamped_x = min(max(raw_x, margin), 1 - margin)
            clamped_y = min(max(raw_y, margin), 1 - margin)
            norm_x = (clamped_x - margin) / (1 - 2 * margin)
            norm_y = (clamped_y - margin) / (1 - 2 * margin)
            screen_x, screen_y = int(norm_x * screen_w), int(norm_y * screen_h)
            screen_x = max(0, min(screen_w - 1, screen_x))
            screen_y = max(0, min(screen_h - 1, screen_y))

            if not lock_cursor:
                pyautogui.moveTo(screen_x, screen_y)
                static_cursor = (screen_x, screen_y)

            # DISTANCES
            d_thumb_index = dist(lm[4], lm[8])
            d_index_middle = dist(lm[8], lm[12])
            d_thumb_middle = dist(lm[4], lm[12])  # NEW: for right click

            # Finger up flags
            index_up = is_up(8, 6, lm)
            middle_up = is_up(12, 10, lm)
            ring_up = is_up(16, 14, lm)
            pinky_up = is_up(20, 18, lm)
            thumb_up = is_up(4, 3, lm)

            # LEFT CLICK
            if d_thumb_index < 0.05:
                if not click_down:
                    gesture_attempts += 1
                    click_down = True
                    lock_cursor = True
                    lock_start_time = time.time()
                elif time.time() - lock_start_time >= click_hold_threshold:
                    pyautogui.moveTo(*static_cursor)
                    pyautogui.click()
                    gesture_correct += 1
                    print("🖱️ Left Click")
            else:
                click_down = False
                lock_cursor = False

            # RIGHT CLICK (Thumb + Middle)
            if d_thumb_middle < 0.05:
                if not drag_mode:
                    gesture_attempts += 1
                    drag_mode = True
                    lock_cursor = True
                    lock_start_time = time.time()
                elif time.time() - lock_start_time >= click_hold_threshold:
                    pyautogui.moveTo(*static_cursor)
                    pyautogui.rightClick()
                    gesture_correct += 1
                    print("🖱️ Right Click")
                    time.sleep(0.3)
            else:
                drag_mode = False
                lock_cursor = False

            # SCROLL
            if all(is_up(t, t-2, lm) for t in [8, 12, 16, 20]):
                if prev_y is not None:
                    diff = screen_y - prev_y
                    if abs(diff) > 10:
                        pyautogui.scroll(-int(diff))
                        print("🌀 Scroll", "Down" if diff > 0 else "Up")
                prev_y = screen_y
            else:
                prev_y = None

            # DRAG
            if d_thumb_index < 0.05:
                if gesture_start_time is None:
                    gesture_start_time = time.time()
                elif time.time() - gesture_start_time > 1 and not drag_mode:
                    pyautogui.mouseDown()
                    drag_mode = True
                    print("✊ Drag Start")
            else:
                gesture_start_time = None
                if drag_mode:
                    pyautogui.mouseUp()
                    drag_mode = False
                    print("🤚 Drag Stop")

            # ZOOM IN: only thumb up
            if thumb_up and not index_up and not middle_up and not ring_up and not pinky_up:
                if time.time() - last_zoom_time > cooldown:
                    pyautogui.hotkey('ctrl', '+')
                    last_zoom_time = time.time()
                    sio.emit('gesture', 'zoom_in')
                    print("🔍 Zoom In")

            # ZOOM OUT: only pinky up
            elif pinky_up and not thumb_up and not index_up and not middle_up and not ring_up:
                if time.time() - last_zoom_time > cooldown:
                    pyautogui.hotkey('ctrl', '-')
                    last_zoom_time = time.time()
                    sio.emit('gesture', 'zoom_out')
                    print("🔎 Zoom Out")

            # OPEN URL: thumb and pinky up, rest down
            elif thumb_up and pinky_up and not index_up and not middle_up and not ring_up:
                if time.time() - last_url_time > cooldown:
                    webbrowser.open(url)
                    last_url_time = time.time()
                    print(f"🌐 Opening website: {url}")
                    sio.emit('gesture', 'open_url')

            # OPEN FILE: only index up
            elif index_up and not middle_up and not ring_up and not pinky_up and not thumb_up:
                if time.time() - last_file_time > cooldown:
                    try:
                        os.startfile(file_path)
                        print(f"📂 Opening file: {file_path}")
                        sio.emit('gesture', 'open_file')
                    except Exception as e:
                        print(f"❌ File open error: {e}")
                    last_file_time = time.time()

    # Performance Log
    if total_frames % 30 == 0:
        hand_acc = (hand_detected_frames / total_frames) * 100
        gesture_acc = (gesture_correct / gesture_attempts) * 100 if gesture_attempts else 0
        print(f"\n🔹 Hand Detection Accuracy: {hand_acc:.2f}%")
        print(f"🔹 Gesture Recognition Accuracy: {gesture_acc:.2f}%")

    cv2.imshow("🖥️ Virtual Mouse", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# Final Report
end_time = time.time()
print("\n🧠 FINAL REPORT")
print(f"🔹 Hand Detection Accuracy: {(hand_detected_frames / total_frames) * 100:.2f}%")
print(f"🔹 Gesture Recognition Accuracy: {(gesture_correct / gesture_attempts) * 100:.2f}%")
print(f"🔹 Avg Latency/Frame: {(end_time - start_time) / total_frames:.4f} sec")

cap.release()
cv2.destroyAllWindows()
