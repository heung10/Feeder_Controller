/* Pulse protocol 5. Same sketch for Nano Every and Arduino Nano ESP32.
   D6 command: 50/100/150 ms LOW = 600/1200/2400 ms motor run.
   D7 direction: HIGH forward; LOW backward. No feedback output.
   Commands are executed on pulse release, after 3 ms stable HIGH validation.
   Upload with motor power disconnected; all controllers must use protocol 5.
*/
#include <Arduino.h>
#if defined(ARDUINO_ARCH_ESP32)
const int IN1 = D3, IN2 = D2, COMMAND = D6, DIRECTION = D7;
#else
const int IN1 = 3, IN2 = 2, COMMAND = 6, DIRECTION = 7;
#endif
// Change per feeder only if its installed motor direction is reversed.
const bool INVERT_MOTOR = false;
const unsigned long ONE_CYCLE_MS = 1200;
const unsigned long REARM_MS = 50, RELEASE_FILTER_MS = 3, MAX_PULSE_MS = 170;
bool armed = false, receiving = false, running = false, candidate = false;
bool directionAtStart = false, highTracking = false, invalid = false;
unsigned long lowAt = 0, highAt = 0, runAt = 0, runDuration = 0, pulseMs = 0;

void stopMotor() { digitalWrite(IN1, LOW); digitalWrite(IN2, LOW); }
unsigned long decodePulse(unsigned long width) {
  if (width >= 40 && width <= 60) return ONE_CYCLE_MS / 2;
  if (width >= 90 && width <= 110) return ONE_CYCLE_MS;
  if (width >= 140 && width <= 160) return ONE_CYCLE_MS * 2;
  return 0;
}
void setup() {
  digitalWrite(IN1, LOW); digitalWrite(IN2, LOW);
  pinMode(IN1, OUTPUT); pinMode(IN2, OUTPUT); stopMotor();
  pinMode(COMMAND, INPUT_PULLUP); pinMode(DIRECTION, INPUT_PULLUP);
}
void loop() {
  unsigned long now = millis();
  bool low = digitalRead(COMMAND) == LOW;
  bool backward = digitalRead(DIRECTION) == LOW;
  if (running) {
    if (now - runAt >= runDuration) {
      stopMotor(); running = false; armed = false; highTracking = false;
    }
    return; // Ignore all new pulses while running; direction cannot change.
  }
  if (receiving) {
    if (backward != directionAtStart) invalid = true;
    if (low) {
      if (candidate) invalid = true; // Reject a release interrupted by noise.
      candidate = false;
      if (now - lowAt > MAX_PULSE_MS) {
        receiving = false; armed = false; highTracking = false;
      }
    } else {
      if (!candidate) { candidate = true; highAt = now; pulseMs = now - lowAt; }
      if (now - highAt >= RELEASE_FILTER_MS) {
        runDuration = invalid ? 0 : decodePulse(pulseMs);
        receiving = false; armed = false; highTracking = false;
        if (runDuration) {
          bool reverseOutput = directionAtStart != INVERT_MOTOR;
          stopMotor();
          digitalWrite(reverseOutput ? IN2 : IN1, HIGH);
          runAt = millis(); running = true;
        }
      }
    }
    return;
  }
  if (!low) {
    if (!highTracking) { highTracking = true; highAt = now; }
    if (now - highAt >= REARM_MS) armed = true;
  } else {
    highTracking = false;
    if (armed) {
      armed = false; receiving = true; lowAt = now;
      directionAtStart = backward; invalid = false; candidate = false;
    }
  }
}
