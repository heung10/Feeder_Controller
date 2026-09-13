/* Protocol 5: three feeders, pulse-width amount + direction, estimated logging.
   Switches 2/3/4; command 8/10/12; direction 9/11/13; shared TTL 7.
   Never drive a feeder line HIGH or enable a Mega pull-up on it.
   FEED,<request id>,<f1>,<f2>,<f3>: 0=off, +/-1=half, +/-2=one, +/-4=two.
   Positive=forward (direction released); negative=backward (direction LOW).
   All selected command pulses END together. No Nano acknowledgement exists.
*/
#include <Arduino.h>
#include <stdlib.h>
#include <string.h>

const byte SWITCHES[3] = {2, 3, 4};
const byte COMMANDS[3] = {8, 10, 12};
const byte DIRECTIONS[3] = {9, 11, 13};
const byte TTL = 7;
const unsigned long DIRECTION_SETUP = 10, TTL_MS = 100, COOLDOWN = 200;
bool busy = false, started = false, pulseOn[3] = {false, false, false};
int amounts[3] = {0, 0, 0};
unsigned long requestId = 0, preparedAt = 0, startedAt = 0;
unsigned long longestPulse = 0, longestRun = 0;
bool physicalSource = false;
unsigned long physicalSeq = 0;
char line[80];
byte lineLength = 0;
bool discardLine = false;
bool pressed[3] = {false, false, false}, handled[3] = {false, false, false};
unsigned long pressedAt[3] = {0, 0, 0}, releasedAt[3] = {0, 0, 0};

void releaseLine(byte pin) { pinMode(pin, INPUT); digitalWrite(pin, LOW); }
void pullLow(byte pin) { digitalWrite(pin, LOW); pinMode(pin, OUTPUT); }
unsigned long pulseWidth(int amount) {
  int units = abs(amount);
  return units == 1 ? 50 : (units == 2 ? 100 : 150);
}
bool validAmount(long a) { return a == 0 || a == 1 || a == -1 || a == 2 || a == -2 || a == 4 || a == -4; }
void reportStatus() {
  Serial.print(busy ? "BUSY," : "READY,"); Serial.println(requestId);
}
void reject(unsigned long id, const char *reason) {
  Serial.print("ERROR,"); Serial.print(id); Serial.print(','); Serial.println(reason);
}
void beginOperation(unsigned long id, const int *values, bool physical) {
  if (busy) { reject(id, "BUSY"); return; }
  requestId = id; physicalSource = physical; longestPulse = 0; longestRun = 0;
  for (byte i = 0; i < 3; ++i) {
    amounts[i] = values[i]; pulseOn[i] = false;
    if (!amounts[i]) continue;
    if (amounts[i] < 0) pullLow(DIRECTIONS[i]); else releaseLine(DIRECTIONS[i]);
    unsigned long width = pulseWidth(amounts[i]);
    unsigned long duration = (unsigned long)abs(amounts[i]) * 600UL;
    if (width > longestPulse) longestPulse = width;
    if (duration > longestRun) longestRun = duration;
  }
  preparedAt = millis(); started = false; busy = true;
  reportStatus();
}
void updateOperation() {
  if (!busy) return;
  unsigned long now = millis();
  if (!started) {
    unsigned long elapsed = now - preparedAt;
    unsigned long endOffset = DIRECTION_SETUP + longestPulse;
    for (byte i = 0; i < 3; ++i) {
      if (amounts[i] && !pulseOn[i] && elapsed >= endOffset - pulseWidth(amounts[i])) {
        pullLow(COMMANDS[i]); pulseOn[i] = true;
      }
    }
    if (elapsed >= endOffset) {
      for (byte i = 0; i < 3; ++i) if (amounts[i]) releaseLine(COMMANDS[i]);
      startedAt = millis(); digitalWrite(TTL, HIGH); started = true;
      Serial.print("START,"); Serial.print(requestId);
      Serial.print(physicalSource ? ",physical," : ",GUI,");
      Serial.print(startedAt);
      for (byte i = 0; i < 3; ++i) { Serial.print(','); Serial.print(amounts[i]); }
      Serial.println();
    }
  } else {
    unsigned long elapsed = now - startedAt;
    if (elapsed >= TTL_MS) digitalWrite(TTL, LOW);
    if (elapsed >= longestRun + COOLDOWN) {
      for (byte i = 0; i < 3; ++i) releaseLine(DIRECTIONS[i]);
      busy = false;
      Serial.print("DONE,"); Serial.println(requestId);
    }
  }
}
bool parseNumber(const char *text, long &value) {
  if (!text || !*text) return false;
  char *end;
  value = strtol(text, &end, 10);
  return *end == '\0';
}
void processCommand() {
  if (strcmp(line, "HELLO") == 0) {
    Serial.println("FEEDER_MEGA,5"); reportStatus(); return;
  }
  if (strcmp(line, "STATUS") == 0) { reportStatus(); return; }
  // Count separators before strtok (which otherwise hides empty fields).
  byte commas = 0;
  for (byte i = 0; line[i]; ++i) if (line[i] == ',') ++commas;
  char *cmd = strtok(line, ",");
  if (!cmd || strcmp(cmd, "FEED") != 0 || commas != 4) { reject(0, "BAD_COMMAND"); return; }
  long id, parsed;
  if (!parseNumber(strtok(NULL, ","), id) || id < 1 || id > 1000000000L) { reject(0, "BAD_ID"); return; }
  int values[3]; bool any = false;
  for (byte i = 0; i < 3; ++i) {
    if (!parseNumber(strtok(NULL, ","), parsed) || !validAmount(parsed)) { reject(id, "BAD_AMOUNT"); return; }
    values[i] = (int)parsed; any |= parsed != 0;
  }
  if (!any || strtok(NULL, ",") != NULL) { reject(id, "EMPTY_SELECTION"); return; }
  beginOperation(id, values, false);
}
void readCommands() {
  // Bounded work; scheduling continues even under incoming serial traffic.
  byte budget = 32;
  while (budget-- && Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      if (!discardLine && lineLength) { line[lineLength] = '\0'; processCommand(); }
      lineLength = 0; discardLine = false;
    } else if (!discardLine) {
      if (lineLength < sizeof(line) - 1) line[lineLength++] = c;
      else { discardLine = true; reject(0, "LINE_TOO_LONG"); }
    }
  }
}
void updateSwitches() {
  unsigned long now = millis();
  for (byte i = 0; i < 3; ++i) {
    bool down = digitalRead(SWITCHES[i]) == LOW;
    if (down && !pressed[i] && now - releasedAt[i] >= 50) {
      pressed[i] = true; pressedAt[i] = now; handled[i] = busy;
    }
    if (down && pressed[i] && !handled[i]) {
      if (busy) handled[i] = true; // Busy presses never queue a later operation.
      else if (now - pressedAt[i] >= 500) {
        handled[i] = true;
        int values[3] = {0, 0, 0}; values[i] = 2;
        beginOperation(++physicalSeq, values, true);
      }
    }
    if (!down && pressed[i]) { pressed[i] = false; releasedAt[i] = now; }
  }
}
void setup() {
  for (byte i = 0; i < 3; ++i) {
    pinMode(SWITCHES[i], INPUT_PULLUP);
    releaseLine(COMMANDS[i]); releaseLine(DIRECTIONS[i]);
  }
  digitalWrite(TTL, LOW); pinMode(TTL, OUTPUT);
  Serial.begin(115200); Serial.println("FEEDER_MEGA,5"); reportStatus();
}
void loop() { updateOperation(); readCommands(); updateOperation(); updateSwitches(); }
