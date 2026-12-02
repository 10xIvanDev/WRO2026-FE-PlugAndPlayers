#include <ESP32Servo.h>

// ===== Pins =====
const int servoPin = 18;
const int trigLeft  = 13;
const int echoLeft  = 14;
const int trigRight = 25;
const int echoRight = 26;
const int in1 = 33;
const int in2 = 32;
const int ena = 4;

// ===== Servo =====
Servo servoMotor;

// ===== PD control variables =====
float Kp = 3.0;
float Kd = 2.0;
float lastDiff = 0.0;

// ===== Ultrasonic variables =====
unsigned long lastUsRead = 0;
const unsigned long usIntervalMs = 50UL;
int ultrasonicoizquierda = 0;
int ultrasonicoderecha = 0;

// ===== Motor control variables =====
bool robotStopped = false;
int direction = 1;      // 1 = forward, -1 = backward
int motorSpeed = 0;     // 0–255

// ===== Mode control =====
enum Mode { PD_AUTONOMOUS, MANUAL };
Mode currentMode = PD_AUTONOMOUS;
int manualServoAngle = 90;

// --- Función para leer distancia ---
int leerDistanciaUltrasonico(int trigPin, int echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  unsigned long duracion = pulseIn(echoPin, HIGH, 30000UL);
  if (duracion == 0) return -1;

  float distanciaF = (duracion * 0.0343f) / 2.0f;
  int distancia = (int)round(distanciaF);
  if (distancia < 0) distancia = 0;
  return distancia;
}

// --- Control del motor ---
void motorControl(int dir, int speed) {
  speed = constrain(speed, 0, 255);
  analogWrite(ena, speed);

  if (dir == 1) {           // forward
    digitalWrite(in1, HIGH);
    digitalWrite(in2, LOW);
  } else if (dir == -1) {   // backward
    digitalWrite(in1, LOW);
    digitalWrite(in2, HIGH);
  } else {                  // stop
    digitalWrite(in1, LOW);
    digitalWrite(in2, LOW);
  }
}

void setup() {
  Serial.begin(115200);

  servoMotor.attach(servoPin);
  servoMotor.write(90);

  pinMode(trigLeft, OUTPUT);
  pinMode(echoLeft, INPUT);
  pinMode(trigRight, OUTPUT);
  pinMode(echoRight, INPUT);

  pinMode(in1, OUTPUT);
  pinMode(in2, OUTPUT);
  pinMode(ena, OUTPUT);

  motorControl(0, 0);
  delay(3000);
  Serial.println("System ready!");
}

void loop() {
  // --- Receive serial data ---
  if (Serial.available()) {
    String inputStr = Serial.readStringUntil('\n');
    inputStr.trim();

    int comma1 = inputStr.indexOf(',');
    int comma2 = inputStr.lastIndexOf(',');

    if (comma1 > 0 && comma2 > comma1) {
      int angle = inputStr.substring(0, comma1).toInt();
      direction = inputStr.substring(comma1 + 1, comma2).toInt();
      motorSpeed = inputStr.substring(comma2 + 1).toInt();

      motorControl(direction, motorSpeed);

      if (angle == 0) {
        currentMode = PD_AUTONOMOUS;
        Serial.println("PD mode (angle=0)");
      } else {
        currentMode = MANUAL;
        manualServoAngle = constrain(angle, 40, 140);
        Serial.print("Manual: angle=");
        Serial.print(manualServoAngle);
        Serial.print(" | dir=");
        Serial.print(direction);
        Serial.print(" | speed=");
        Serial.println(motorSpeed);
      }
    }
  }

  // --- PD autonomous mode ---
  if (currentMode == PD_AUTONOMOUS && !robotStopped && millis() - lastUsRead >= usIntervalMs) {
    lastUsRead = millis();

    ultrasonicoizquierda = leerDistanciaUltrasonico(trigLeft, echoLeft);
    ultrasonicoderecha   = leerDistanciaUltrasonico(trigRight, echoRight);

    if (ultrasonicoizquierda != -1 && ultrasonicoderecha != -1) {
      float diff = ultrasonicoizquierda - ultrasonicoderecha;
      float dDiff = diff - lastDiff;
      lastDiff = diff;

      float pdOutput = Kp * diff + Kd * dDiff;
      int servoAngle = 90 + pdOutput;
      servoAngle = constrain(servoAngle, 50, 130);
      servoMotor.write(servoAngle);

      Serial.print("Left: "); Serial.print(ultrasonicoizquierda);
      Serial.print(" Right: "); Serial.print(ultrasonicoderecha);
      Serial.print(" Diff: "); Serial.print(diff);
      Serial.print(" Servo: "); Serial.println(servoAngle);
    }
  }

  // --- Manual mode ---
  if (currentMode == MANUAL) {
    int adjustedAngle = manualServoAngle;
    const int minDistance = 3;
    const int straightAngle = 90;

    ultrasonicoizquierda = leerDistanciaUltrasonico(trigLeft, echoLeft);
    ultrasonicoderecha   = leerDistanciaUltrasonico(trigRight, echoRight);

    int delta = manualServoAngle - straightAngle;

    if (ultrasonicoizquierda != -1 && ultrasonicoizquierda <= minDistance && delta < 0) {
      adjustedAngle = straightAngle;
      Serial.println("⚠️ Left wall too close — clamping angle.");
    }
    if (ultrasonicoderecha != -1 && ultrasonicoderecha <= minDistance && delta > 0) {
      adjustedAngle = straightAngle;
      Serial.println("⚠️ Right wall too close — clamping angle.");
    }

    servoMotor.write(adjustedAngle);

    Serial.print("Manual angle: "); Serial.print(manualServoAngle);
    Serial.print(" | Adjusted: "); Serial.print(adjustedAngle);
    Serial.print(" | L: "); Serial.print(ultrasonicoizquierda);
    Serial.print(" | R: "); Serial.println(ultrasonicoderecha);
  }
}

