const int IN1 = 3;
const int IN2 = 2;

const unsigned long ONE_TURN_TIME = 1500;


void setup() {
  // Prepare the output states before enabling the output pins.
  digitalWrite(IN1, LOW);
  digitalWrite(IN2, LOW);

  pinMode(IN1, OUTPUT);
  pinMode(IN2, OUTPUT);

  // Allow power to stabilize.
  delay(1000);

  // Rotate in the desired direction.
  digitalWrite(IN2, LOW);
  digitalWrite(IN1, HIGH);

  delay(ONE_TURN_TIME);

  // Stop.
  digitalWrite(IN1, LOW);
  digitalWrite(IN2, LOW);
}

void loop() {
}