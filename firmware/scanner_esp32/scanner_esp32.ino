
#include <Arduino.h>
#include <math.h>

// Polaczenia ESP32 -> Pololu
const int STEP_PIN = 25;
const int DIR_PIN = 26;
const int ENABLE_PIN = 27;

// Parametry silnika i przekladni
const int FULL_STEPS = 200;
const int MICROSTEPS = 1;
const float GEAR_RATIO = 13.0f;

// Czas impulsow
const int PULSE_US = 15000;

// Aktualny kierunek
int direction = 0;

const float MOTOR_STEPS = FULL_STEPS * MICROSTEPS;
const float TABLE_STEPS = MOTOR_STEPS * GEAR_RATIO;

// Wykonanie zadanej liczby krokow
void moveSteps(long steps, int dir) {
  digitalWrite(STEP_PIN, LOW);
  digitalWrite(DIR_PIN, dir);
  delayMicroseconds(20);

  // Wlaczenie wyjsc silnika
  digitalWrite(ENABLE_PIN, HIGH);
  delay(100);

  for (long i = 0; i < steps; i++) {
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(PULSE_US);

    digitalWrite(STEP_PIN, LOW);
    delayMicroseconds(PULSE_US);
  }

  // Utrzymaj silnik w pozycji przez 2 sekundy
  delay(2000);

  // Wylacz uzwojenia po ruchu
  digitalWrite(ENABLE_PIN, LOW);

  Serial.println("OK");
}

// Obrot walu silnika o zadany kat
void moveMotor(float angle) {
  long steps = lround(fabs(angle) * MOTOR_STEPS / 360.0f);

  int dir = direction;
  if (angle < 0) dir = 1 - direction;

  moveSteps(steps, dir);
}

// Obrot calej platformy o zadany kat
void moveTable(float angle) {
  long steps = lround(fabs(angle) * TABLE_STEPS / 360.0f);

  int dir = direction;
  if (angle < 0) dir = 1 - direction;

  moveSteps(steps, dir);
}

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(100);

  digitalWrite(ENABLE_PIN, LOW);
  pinMode(ENABLE_PIN, OUTPUT);

  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN, OUTPUT);

  digitalWrite(STEP_PIN, LOW);
  digitalWrite(DIR_PIN, LOW);
}

void loop() {
  if (!Serial.available()) return;

  String command = Serial.readStringUntil('\n');
  command.trim();
  command.toUpperCase();

  if (command == "PING") {
    Serial.println("PONG");
  }

  else if (command == "STATUS") {
    Serial.print("READY DIR=");
    Serial.println(direction);
  }

  else if (command == "DIR 0" || command == "DIR 1") {
    direction = command.endsWith("1") ? 1 : 0;
    digitalWrite(DIR_PIN, direction);
    Serial.println("OK");
  }

  else if (command.startsWith("PULSE ")) {
    long steps = command.substring(6).toInt();

    if (steps > 0 && steps <= 50000) {
      moveSteps(steps, direction);
    } else {
      Serial.println("ERR PULSE");
    }
  }

  else if (command.startsWith("MOTOR ")) {
    float angle = command.substring(6).toFloat();

    if (angle != 0 && fabs(angle) <= 360) {
      moveMotor(angle);
    } else {
      Serial.println("ERR MOTOR");
    }
  }

  else if (command.startsWith("TABLE ")) {
    float angle = command.substring(6).toFloat();

    if (angle != 0 && fabs(angle) <= 360) {
      moveTable(angle);
    } else {
      Serial.println("ERR TABLE");
    }
  }

  else if (command == "HOLD") {
    digitalWrite(ENABLE_PIN, HIGH);
    Serial.println("HOLD - 10 sekund");

    delay(10000);

    digitalWrite(ENABLE_PIN, LOW);
    Serial.println("OK");
  }

  else if (command == "OFF") {
    digitalWrite(ENABLE_PIN, LOW);
    Serial.println("SILNIK WYLACZONY");
  }

  else {
    Serial.println("ERR UNKNOWN COMMAND");
  }
}
