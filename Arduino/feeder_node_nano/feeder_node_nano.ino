const int IN1 = 3; // can be changed based on the rotation direction
const int IN2 = 2;
const int triggerPin = 6;

const unsigned long ONE_TURN_TIME = 1500;   // 1 cycle
const unsigned long TRIGGER_HOLD_TIME = 500; // must stay LOW for 500 ms

void setup() {
  pinMode(IN1, OUTPUT);
  pinMode(IN2, OUTPUT);
  pinMode(triggerPin, INPUT_PULLUP);

  digitalWrite(IN1, LOW);
  digitalWrite(IN2, LOW);
}

void loop() {
  bool state = digitalRead(triggerPin);

  if (state == LOW) {
    unsigned long t0 = millis();

    while (digitalRead(triggerPin) == LOW) {
      if (millis() - t0 >= TRIGGER_HOLD_TIME) {
        digitalWrite(IN1, HIGH);
        digitalWrite(IN2, LOW);

        delay(ONE_TURN_TIME);

        digitalWrite(IN1, LOW);
        digitalWrite(IN2, LOW);

        while (digitalRead(triggerPin) == LOW) {
          delay(1);
        }

        delay(50);
        break;
      }
      delay(1);
    }
  }
}