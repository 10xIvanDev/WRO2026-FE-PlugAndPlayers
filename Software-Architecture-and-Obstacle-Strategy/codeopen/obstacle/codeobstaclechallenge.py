import cv2
import numpy as np
import serial
import time

# --- Serial setup ---
try:
    ser = serial.Serial('/dev/ttyUSB0', 115200, timeout=1)
    time.sleep(2)
except serial.SerialException:
    print("ESP32 not found. Running in simulation mode.")
    ser = None

# --- Camera setup ---
cap = cv2.VideoCapture(0, cv2.CAP_V4L2)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)

frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
print(f"Resolution: {frame_width}x{frame_height}")

# --- ROI parameters ---
ROI_HEIGHT = 80
ROI_WIDTH = 160
ROI_Y = frame_height - ROI_HEIGHT - 20
ROI_LEFT_X = 60
ROI_RIGHT_X = frame_width - ROI_WIDTH - 60

# --- HSV range for black ---
lower_black = np.array([0, 0, 0])
upper_black = np.array([180, 255, 50])

# --- State variables ---
decision_made = False
side_decided = None

def send_side(label):
    """Send ONLY 'left' or 'right' to the ESP32"""
    if ser:
        ser.write((label + "\n").encode())
    print(f"Sent: {label}")

print("Camera started. Waiting for ESP32'BEGIN' signal...")

while True:
    # --- Wait for BEGIN from ESP32 ---
    if ser:
        line = ser.readline().decode().strip()
        if line == "BEGIN":
            print("Received BEGIN from ESP32.Starting detection...")
            decision_made = False
            side_decided = None
        else:
            continue
    else:
        # If serial not connected, continue anyway (simulation mode)
        line = "BEGIN"
        decision_made = False
        side_decided = None

    # --- Detection loop until decision is made ---
    while not decision_made:
        ret, frame = cap.read()
        if not ret:
            break

        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        left_roi = frame[ROI_Y:ROI_Y+ROI_HEIGHT, ROI_LEFT_X:ROI_LEFT_X+ROI_WIDTH]
        right_roi = frame[ROI_Y:ROI_Y+ROI_HEIGHT, ROI_RIGHT_X:ROI_RIGHT_X+ROI_WIDTH]

        mask_left = cv2.inRange(cv2.cvtColor(left_roi, cv2.COLOR_BGR2HSV), lower_black, upper_black)
        mask_right = cv2.inRange(cv2.cvtColor(right_roi, cv2.COLOR_BGR2HSV), lower_black, upper_black)

        left_black_ratio = np.sum(mask_left > 0) / mask_left.size
        right_black_ratio = np.sum(mask_right > 0) / mask_right.size

        cv2.rectangle(frame, (ROI_LEFT_X, ROI_Y), (ROI_LEFT_X + ROI_WIDTH, ROI_Y + ROI_HEIGHT), (0, 255, 0), 2)
        cv2.rectangle(frame, (ROI_RIGHT_X, ROI_Y), (ROI_RIGHT_X + ROI_WIDTH, ROI_Y + ROI_HEIGHT), (0, 255, 0), 2)

        cv2.putText(frame, f"L:{left_black_ratio:.2f}", (ROI_LEFT_X, ROI_Y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        cv2.putText(frame, f"R:{right_black_ratio:.2f}", (ROI_RIGHT_X, ROI_Y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        # --- Decide only once ---
        if left_black_ratio < right_black_ratio:
            side_decided = "left"
            send_side("left")
            decision_made = True
        elif right_black_ratio < left_black_ratio:
            side_decided = "right"
            send_side("right")
            decision_made = True

        cv2.imshow("Parking Exit Detection", frame)
        if cv2.waitKey(1) & 0xFF == 27:
            break

cap.release()
cv2.destroyAllWindows()


segundo codigo
import cv2
import numpy as np
import serial
import time


# --- Serial setup ---
ser = None

try:
    ser = serial.Serial('/dev/ttyUSB0', 115200, timeout=1)
    print("Connected to ESP32 at /dev/ttyUSB0")
    time.sleep(2)  # Wait for ESP32 to reset
except serial.SerialException:
    print("Could not open /dev/ttyUSB0, trying /dev/ttyUSB1...")

    try:
        ser = serial.Serial('/dev/ttyUSB1', 115200, timeout=1)
        print("Connected to ESP32 at /dev/ttyUSB1")
        time.sleep(2)
    except serial.SerialException:
        print("ESP32 not found. Running in simulation mode.")
        ser = None


# --- Camera setup ---
cap = cv2.VideoCapture(0, cv2.CAP_V4L2)
if not cap.isOpened():
    print("Could not open camera")
    exit()


# ensure resolution
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)

frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
print(f"Resolution: {frame_width}x{frame_height}")

pink_counter = 0   # <<--- declare once at top
pink_seen = False
pink_cooldown_ms = 10000       # 10 seconds cooldown
last_pink_time = 0             # timestamp of last detection
stop_timer_started = False
stop_start_time = 0
car_stopped = False


# --- Servo limits ---
SERVO_MIN = 55
SERVO_MAX = 125
SERVO_CENTER = 90

# --- Movement constants ---
FORWARD = 1
BACKWARD = -1
BASE_SPEED = 150

# --- Targets (20% and 80% of frame) ---
TARGET_RED = int(frame_width * 0.18)
TARGET_GREEN = int(frame_width * 0.82)

# --- Direct mapping params ---
MAX_DIST_PIX = 180  # distance (pixels) that maps to full deflection

# --- Detection params ---
MIN_WIDTH = 39  # minimum width to consider an object valid

# --- Morphological kernel ---
kernel = np.ones((5, 5), np.uint8)


# --- Clamp helper ---
def clamp(v, lo, hi):
    return max(lo, min(hi, v))

# --- Send command to ESP32 ---
def send_to_esp(angle, direction, speed):
    msg = f"{angle},{direction},{speed}\n"
    if ser:
        ser.write(msg.encode())
    print(f"Sent: {msg.strip()}")

# --- Servo mapping for RED ---
def map_servo_for_red(obj_x, target_x):
    d = obj_x - target_x
    d = clamp(d, -MAX_DIST_PIX, MAX_DIST_PIX)
    if d >= 0:
        angle = SERVO_CENTER - (SERVO_CENTER - SERVO_MIN) * (d / MAX_DIST_PIX)
    else:
        angle = SERVO_CENTER + (SERVO_MAX - SERVO_CENTER) * (abs(d) / MAX_DIST_PIX)
    return int(clamp(round(angle), SERVO_MIN, SERVO_MAX))

# --- Servo mapping for GREEN ---
def map_servo_for_green(obj_x, target_x):
    d = target_x - obj_x
    d = clamp(d, -MAX_DIST_PIX, MAX_DIST_PIX)
    if d >= 0:
        angle = SERVO_CENTER + (SERVO_MAX - SERVO_CENTER) * (d / MAX_DIST_PIX)
    else:
        angle = SERVO_CENTER - (SERVO_CENTER - SERVO_MIN) * (abs(d) / MAX_DIST_PIX)
    return int(clamp(round(angle), SERVO_MIN, SERVO_MAX))

# initial servo angle
servo_angle = SERVO_CENTER

# --- Main loop ---
while True:
    ret, frame = cap.read()
    if not ret:
        break

    if car_stopped:
        send_to_esp(0, 0, 0)
        cv2.putText(frame, "STOPPED", (10, 110),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        cv2.imshow("Direct Steering (Red/Green)", frame)
        if cv2.waitKey(1) & 0xFF == 27:
            break
        continue

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # --- Red mask ---
    lower_red1 = np.array([0, 100, 20])
    upper_red1 = np.array([5, 255, 255])
    lower_red2 = np.array([175, 50, 20])
    upper_red2 = np.array([180, 255, 255])
    mask_red = cv2.bitwise_or(cv2.inRange(hsv, lower_red1, upper_red1),
                              cv2.inRange(hsv, lower_red2, upper_red2))

    # --- Green mask ---
    lower_green = np.array([40, 40, 20])
    upper_green = np.array([85, 255, 255])
    mask_green = cv2.inRange(hsv, lower_green, upper_green)

    # --- Morphological cleanup ---
    mask_red = cv2.morphologyEx(mask_red, cv2.MORPH_OPEN, kernel)
    mask_green = cv2.morphologyEx(mask_green, cv2.MORPH_OPEN, kernel)

    # --- Find contours ---
    contours_red, _ = cv2.findContours(mask_red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours_green, _ = cv2.findContours(mask_green, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    biggest_object = None
    
    # --- Pink mask ---
    lower_pink = np.array([140, 50, 80])
    upper_pink = np.array([175, 255, 255])
    mask_pink = cv2.inRange(hsv, lower_pink, upper_pink)
    mask_pink = cv2.morphologyEx(mask_pink, cv2.MORPH_OPEN, kernel)
    
    pink_detected = False   # must be reset every frame

    # --- Pink contours ---
    contours_pink, _ = cv2.findContours(mask_pink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours_pink:
        area = cv2.contourArea(cnt)
        if area > 3000:
            pink_detected = True
            x, y, w, h = cv2.boundingRect(cnt)
            cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 0, 255), 2)
            cv2.putText(frame, "PINK", (x, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 2)

    current_time = time.time() * 1000  # ms for cooldown

    # -------- COUNTING LOGIC WITH COOLDOWN --------
    if pink_detected:
        if not pink_seen:
            if current_time - last_pink_time >= pink_cooldown_ms:
                pink_counter += 1
                last_pink_time = current_time
                print("Pink count:", pink_counter)

                # Start stop timer when pink=3
                if pink_counter == 3:
                    print("3 pinks reached starting3s stop timer")
                    stop_timer_started = True
                    stop_start_time = time.time()
    else:
        pink_seen = False  # reset when pink disappears

    # -------- DELAYED MOTOR STOP (3 seconds after 3rd pink) --------
    if stop_timer_started:
        if time.time() - stop_start_time >= 2:
            print("3 seconds passed STOPPING CAR")
            send_to_esp(0, 0, 0)
            stop_timer_started = False
            car_stopped = True

    # memory for next frame
    pink_seen = pink_detected


    # --- Find biggest red ---
    if contours_red:
        biggest_red = max(contours_red, key=cv2.contourArea)
        x, y, w, h = cv2.boundingRect(biggest_red)
        cy = y + h // 2
        y_min = int(frame_height * 0.15)
        y_max = int(frame_height * 0.85)
        if w >= MIN_WIDTH and y_min <= cy <= y_max:
            cx = x + w // 2
            biggest_object = ("red", cx, cy, int(w))
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)

    # --- Find biggest green ---
    if contours_green:
        biggest_green = max(contours_green, key=cv2.contourArea)
        x, y, w, h = cv2.boundingRect(biggest_green)
        cy = y + h // 2
        y_min = int(frame_height * 0.25)
        y_max = int(frame_height * 0.85)
        if w >= MIN_WIDTH and y_min <= cy <= y_max:
            cx = x + w // 2
            if biggest_object is None or w > biggest_object[3]:
                biggest_object = ("green", cx, cy, int(w))
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)

    # Draw target lines
    cv2.line(frame, (TARGET_RED, 0), (TARGET_RED, frame_height), (0, 0, 180), 2)
    cv2.line(frame, (TARGET_GREEN, 0), (TARGET_GREEN, frame_height), (0, 180, 0), 2)
    y_min = int(frame_height * 0.15)
    y_max = int(frame_height * 0.85)
    cv2.rectangle(frame, (0, y_min), (frame_width, y_max), (200, 200, 0), 2)

    # --- Steering logic ---
    if biggest_object:
        color, obj_x, obj_y, obj_width = biggest_object
        if color == "red":
            servo_angle = map_servo_for_red(obj_x, TARGET_RED)
        else:
            servo_angle = map_servo_for_green(obj_x, TARGET_GREEN)

        send_to_esp(servo_angle, FORWARD, BASE_SPEED)

        c = (0, 0, 255) if color == "red" else (0, 255, 0)
        cv2.circle(frame, (obj_x, obj_y), 6, c, -1)
        cv2.putText(frame, f"{color.upper()} X={obj_x} W={obj_width}",
                    (max(0, obj_x - 80), max(20, obj_y - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 2)
    else:
        send_to_esp(0, FORWARD, BASE_SPEED)

    cv2.putText(frame, f"Angle={servo_angle}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
    
    cv2.putText(frame, f"PINK COUNT: {pink_counter}", (10, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 0, 255), 2)
    cv2.imshow("Direct Steering (Red/Green)", frame)
    if cv2.waitKey(1) & 0xFF == 27:
        break

cap.release()
cv2.destroyAllWindows()