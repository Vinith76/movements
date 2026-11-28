/*
 * ScareX ESP32 motor bridge.
 * USB serial protocol: 115200 baud, newline-terminated ASCII commands.
 */

// ============================ Pin configuration ============================
// L298N #1: six-wheel drive (three left and three right motors in parallel)
constexpr int WHEEL_LEFT_ENABLE_PIN = 25;
constexpr int WHEEL_LEFT_IN1_PIN = 26;
constexpr int WHEEL_LEFT_IN2_PIN = 27;
constexpr int WHEEL_RIGHT_IN1_PIN = 14;
constexpr int WHEEL_RIGHT_IN2_PIN = 12;
constexpr int WHEEL_RIGHT_ENABLE_PIN = 13;

// L298N #2: flap mechanism
constexpr int FLAP_IN1_PIN = 4;
constexpr int FLAP_IN2_PIN = 16;
constexpr int FLAP_ENABLE_PIN = 17;

constexpr uint32_t SERIAL_BAUD = 115200;
constexpr uint32_t COMMAND_TIMEOUT_MS = 500;
constexpr uint32_t RAMP_INTERVAL_MS = 10;
constexpr uint8_t PWM_STEP = 12;  // Maximum PWM change per 10 ms.
constexpr uint32_t PWM_FREQUENCY = 18000;
constexpr uint8_t PWM_RESOLUTION = 8;

constexpr int LEFT_PWM_CHANNEL = 0;
constexpr int RIGHT_PWM_CHANNEL = 1;
constexpr int FLAP_PWM_CHANNEL = 2;

int targetLeft = 0;
int targetRight = 0;
int currentLeft = 0;
int currentRight = 0;
int targetFlap = 0;
int currentFlap = 0;
int flapDirection = 0;
bool estopLatched = false;
uint32_t lastValidCommandMs = 0;
uint32_t lastRampMs = 0;
String inputLine;

bool parseInteger(const String &token, int *value) {
  if (token.length() == 0) return false;
  char *end = nullptr;
  long parsed = strtol(token.c_str(), &end, 10);
  if (*end != '\0') return false;
  *value = static_cast<int>(parsed);
  return true;
}

void setDirectionPins(int value, int in1, int in2) {
  if (value > 0) {
    digitalWrite(in1, HIGH); digitalWrite(in2, LOW);
  } else if (value < 0) {
    digitalWrite(in1, LOW); digitalWrite(in2, HIGH);
  } else {
    digitalWrite(in1, LOW); digitalWrite(in2, LOW);
  }
}

void applyWheelOutput(int left, int right) {
  setDirectionPins(left, WHEEL_LEFT_IN1_PIN, WHEEL_LEFT_IN2_PIN);
  setDirectionPins(right, WHEEL_RIGHT_IN1_PIN, WHEEL_RIGHT_IN2_PIN);
  ledcWrite(LEFT_PWM_CHANNEL, abs(left));
  ledcWrite(RIGHT_PWM_CHANNEL, abs(right));
}

void applyFlapOutput(int speed) {
  if (speed == 0) {
    digitalWrite(FLAP_IN1_PIN, LOW); digitalWrite(FLAP_IN2_PIN, LOW);
  } else if (flapDirection == 0) {
    digitalWrite(FLAP_IN1_PIN, HIGH); digitalWrite(FLAP_IN2_PIN, LOW);
  } else {
    digitalWrite(FLAP_IN1_PIN, LOW); digitalWrite(FLAP_IN2_PIN, HIGH);
  }
  ledcWrite(FLAP_PWM_CHANNEL, speed);
}

int rampToward(int current, int target) {
  if (current < target) return min(current + PWM_STEP, target);
  if (current > target) return max(current - PWM_STEP, target);
  return current;
}

void forceStop() {
  targetLeft = targetRight = targetFlap = 0;
  currentLeft = currentRight = currentFlap = 0;
  applyWheelOutput(0, 0);
  applyFlapOutput(0);
}

void replyStatus() {
  Serial.printf("STATUS DRIVE %d %d FLAP %d %d ESTOP %d\n", currentLeft, currentRight,
                currentFlap, flapDirection, estopLatched ? 1 : 0);
}

void handleCommand(String line) {
  line.trim();
  if (line.length() == 0) return;
  int firstSpace = line.indexOf(' ');
  String command = (firstSpace < 0 ? line : line.substring(0, firstSpace));
  command.toUpperCase();
  String args = firstSpace < 0 ? "" : line.substring(firstSpace + 1);
  args.trim();

  if (command == "PING" && args.length() == 0) {
    lastValidCommandMs = millis(); Serial.println("PONG"); return;
  }
  if (command == "STATUS" && args.length() == 0) {
    lastValidCommandMs = millis(); replyStatus(); return;
  }
  if (command == "ESTOP" && args.length() == 0) {
    estopLatched = true; forceStop(); lastValidCommandMs = millis(); Serial.println("OK"); return;
  }
  if (command == "RESET" && args.length() == 0) {
    estopLatched = false; forceStop(); lastValidCommandMs = millis(); Serial.println("OK"); return;
  }
  if (command == "STOP" && args.length() == 0) {
    targetLeft = targetRight = 0; lastValidCommandMs = millis(); Serial.println("OK"); return;
  }
  if (command == "FLAP_STOP" && args.length() == 0) {
    targetFlap = 0; lastValidCommandMs = millis(); Serial.println("OK"); return;
  }

  int separator = args.indexOf(' ');
  String first = separator < 0 ? args : args.substring(0, separator);
  String second = separator < 0 ? "" : args.substring(separator + 1);
  second.trim();
  int a, b;
  if (command == "DRIVE") {
    if (!parseInteger(first, &a) || !parseInteger(second, &b)) { Serial.println("ERR DRIVE requires two integers"); return; }
    if (a < -255 || a > 255 || b < -255 || b > 255) { Serial.println("ERR DRIVE range -255..255"); return; }
    if (estopLatched) { Serial.println("OK ESTOP_LATCHED"); return; }
    targetLeft = a; targetRight = b; lastValidCommandMs = millis(); Serial.println("OK"); return;
  }
  if (command == "FLAP") {
    if (!parseInteger(first, &a) || !parseInteger(second, &b)) { Serial.println("ERR FLAP requires speed and direction"); return; }
    if (a < 0 || a > 255 || (b != 0 && b != 1)) { Serial.println("ERR FLAP range speed 0..255, direction 0|1"); return; }
    if (estopLatched) { Serial.println("OK ESTOP_LATCHED"); return; }
    targetFlap = a; flapDirection = b; lastValidCommandMs = millis(); Serial.println("OK"); return;
  }
  Serial.println("ERR unknown command");
}

void setup() {
  // GPIO12 is a boot strapping pin. Drive it LOW immediately so the L298N input
  // has a known safe state during boot and does not affect ESP32 boot mode.
  pinMode(WHEEL_RIGHT_IN2_PIN, OUTPUT);
  digitalWrite(WHEEL_RIGHT_IN2_PIN, LOW);
  pinMode(WHEEL_LEFT_IN1_PIN, OUTPUT); pinMode(WHEEL_LEFT_IN2_PIN, OUTPUT);
  pinMode(WHEEL_RIGHT_IN1_PIN, OUTPUT);
  pinMode(FLAP_IN1_PIN, OUTPUT); pinMode(FLAP_IN2_PIN, OUTPUT);
  ledcSetup(LEFT_PWM_CHANNEL, PWM_FREQUENCY, PWM_RESOLUTION);
  ledcSetup(RIGHT_PWM_CHANNEL, PWM_FREQUENCY, PWM_RESOLUTION);
  ledcSetup(FLAP_PWM_CHANNEL, PWM_FREQUENCY, PWM_RESOLUTION);
  ledcAttachPin(WHEEL_LEFT_ENABLE_PIN, LEFT_PWM_CHANNEL);
  ledcAttachPin(WHEEL_RIGHT_ENABLE_PIN, RIGHT_PWM_CHANNEL);
  ledcAttachPin(FLAP_ENABLE_PIN, FLAP_PWM_CHANNEL);
  forceStop();  // Motors are off at boot.
  Serial.begin(SERIAL_BAUD);
  lastValidCommandMs = millis();
}

void loop() {
  while (Serial.available()) {
    char c = static_cast<char>(Serial.read());
    if (c == '\n') { handleCommand(inputLine); inputLine = ""; }
    else if (c != '\r') {
      if (inputLine.length() < 96) inputLine += c;
      else { inputLine = ""; Serial.println("ERR command too long"); }
    }
  }
  uint32_t now = millis();
  if (now - lastValidCommandMs > COMMAND_TIMEOUT_MS) forceStop();
  if (now - lastRampMs >= RAMP_INTERVAL_MS) {
    lastRampMs = now;
    currentLeft = rampToward(currentLeft, targetLeft);
    currentRight = rampToward(currentRight, targetRight);
    currentFlap = rampToward(currentFlap, targetFlap);
    applyWheelOutput(currentLeft, currentRight);
    applyFlapOutput(currentFlap);
  }
}
