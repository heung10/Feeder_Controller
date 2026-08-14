/*
  Arduino Mega feeder host

  The feeder-driving logic intentionally retains the original, tested blocking
  structure. USB serial reporting is added on top and does not control feeders.

  Serial output at 115200 baud:
    FEEDER_MEGA,2,READY
    FEEDER_OPERATE,<feeder_number>,<mega_millis>
*/

const int switch1Pin = 2;
const int switch2Pin = 3;
const int trigger1Pin = 4;
const int trigger2Pin = 5;
const int gpioLogPin = 6;

const unsigned long BUTTON_HOLD_TIME = 500;
const unsigned long FEEDER_TRIGGER_DELAY = 500;
const unsigned long GPIO_PULSE_TIME = 100;

void reportFeederOperation(int feeder) {
  Serial.print("FEEDER_OPERATE,");
  Serial.print(feeder);
  Serial.print(',');
  Serial.println(millis());
}

void setup() {
  pinMode(switch1Pin, INPUT_PULLUP);
  pinMode(switch2Pin, INPUT_PULLUP);

  pinMode(trigger1Pin, INPUT);
  pinMode(trigger2Pin, INPUT);

  pinMode(gpioLogPin, OUTPUT);
  digitalWrite(gpioLogPin, LOW);

  Serial.begin(115200);
  Serial.println("FEEDER_MEGA,2,READY");
}

void loop() {
  if (digitalRead(switch1Pin) == LOW) {
    unsigned long t0 = millis();

    while (digitalRead(switch1Pin) == LOW) {
      if (millis() - t0 >= BUTTON_HOLD_TIME) {
        pinMode(trigger1Pin, OUTPUT);
        digitalWrite(trigger1Pin, LOW);

        delay(FEEDER_TRIGGER_DELAY);

        // The Nano has now seen a 500 ms LOW trigger and is expected to start.
        reportFeederOperation(1);

        digitalWrite(gpioLogPin, HIGH);
        delay(GPIO_PULSE_TIME);
        digitalWrite(gpioLogPin, LOW);

        pinMode(trigger1Pin, INPUT);

        while (digitalRead(switch1Pin) == LOW) {
          delay(1);
        }

        delay(50);
        break;
      }

      delay(1);
    }
  }

  if (digitalRead(switch2Pin) == LOW) {
    unsigned long t0 = millis();

    while (digitalRead(switch2Pin) == LOW) {
      if (millis() - t0 >= BUTTON_HOLD_TIME) {
        pinMode(trigger2Pin, OUTPUT);
        digitalWrite(trigger2Pin, LOW);

        delay(FEEDER_TRIGGER_DELAY);

        // The Nano has now seen a 500 ms LOW trigger and is expected to start.
        reportFeederOperation(2);

        digitalWrite(gpioLogPin, HIGH);
        delay(GPIO_PULSE_TIME);
        digitalWrite(gpioLogPin, LOW);

        pinMode(trigger2Pin, INPUT);

        while (digitalRead(switch2Pin) == LOW) {
          delay(1);
        }

        delay(50);
        break;
      }

      delay(1);
    }
  }
}
