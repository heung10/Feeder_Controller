#include "Arduino.h"
namespace mega {
#include "../Arduino/feeder_host_mega/feeder_host_mega.ino"
}
namespace nano1 {
#include "../Arduino/feeder_node_nano/feeder_node_nano.ino"
}
namespace nano2 {
#include "../Arduino/feeder_node_nano/feeder_node_nano.ino"
}
namespace nano3 {
#include "../Arduino/feeder_node_nano/feeder_node_nano.ino"
}
struct Edge { unsigned long time; int board, pin, level; };
std::vector<Edge> edges;
void step() {
  int before[4][64];
  for (int b = 0; b < 4; ++b) for (int p = 0; p < 64; ++p) before[b][p] = boards[b].levels[p];
  boardIndex = 0; mega::loop();
  for (int b = 1; b < 4; ++b) {
    for (int offset = 0; offset < 2; ++offset) {
      int masterPin = 8 + (b - 1) * 2 + offset;
      boards[b].external[6 + offset] = boards[0].modes[masterPin] == OUTPUT ? boards[0].levels[masterPin] : HIGH;
      assert(boards[0].modes[masterPin] != INPUT_PULLUP);
      assert(boards[0].levels[masterPin] == LOW);
    }
    boardIndex = b;
    if (b == 1) nano1::loop();
    if (b == 2) nano2::loop();
    if (b == 3) nano3::loop();
  }
  for (int b = 0; b < 4; ++b) for (int p = 0; p < 64; ++p)
    if (before[b][p] != boards[b].levels[p]) edges.push_back({clockMs, b, p, boards[b].levels[p]});
  ++clockMs;
}
void advance(unsigned long n) { while(n--) step(); }
void command(const std::string &s) { Serial.input += s + "\n"; advance(1); }
int countText(const std::string &s) {
  int n = 0; size_t pos = 0;
  while ((pos = Serial.output.find(s, pos)) != std::string::npos) { ++n; pos += s.size(); }
  return n;
}
void nanoPulse(unsigned long width, bool changeDirection = false, bool glitch = false) {
  boardIndex = 1;
  boards[1].external[6] = HIGH; boards[1].external[7] = HIGH;
  for (int i = 0; i < 60; ++i) { nano1::loop(); ++clockMs; }
  boards[1].external[6] = LOW;
  for (unsigned long i = 0; i < width; ++i) {
    if (changeDirection && i == 20) boards[1].external[7] = LOW;
    nano1::loop(); ++clockMs;
  }
  boards[1].external[6] = HIGH; nano1::loop(); ++clockMs;
  if (glitch) { boards[1].external[6] = LOW; nano1::loop(); ++clockMs; boards[1].external[6] = HIGH; }
  for (int i = 0; i < 5; ++i) { nano1::loop(); ++clockMs; }
}
int main() {
  boardIndex = 0; mega::setup();
  boardIndex = 1; nano1::setup(); boardIndex = 2; nano2::setup(); boardIndex = 3; nano3::setup();
  advance(100);
  command("FEED,1,0,-1,4");
  assert(mega::busy);
  advance(20); command("FEED,2,2,0,0");
  assert(Serial.output.find("ERROR,2,BUSY") != std::string::npos);
  advance(2800);
  assert(!mega::busy && !nano2::running && !nano3::running);
  assert(countText("START,") == 1);
  assert(Serial.output.find("START,1,GUI,") != std::string::npos);
  unsigned long start2=0,start3=0,stop2=0,stop3=0,ttlOn=0,ttlOff=0;
  for (auto e : edges) {
    if(e.board==2 && e.pin==2) (e.level ? start2 : stop2)=e.time;
    if(e.board==3 && e.pin==3) (e.level ? start3 : stop3)=e.time;
    if(e.board==0 && e.pin==7) (e.level ? ttlOn : ttlOff)=e.time;
  }
  assert(start2 == start3 && start2 == ttlOn + 3);
  assert(stop2-start2 == 600 && stop3-start3 == 2400 && ttlOff-ttlOn == 100);
  command("FEED,3,0,0,0"); command("FEED,4,3,0,0"); command("FEED,5,2,,0");
  command(std::string(90,'x') + "FEED,6,2,0,0"); advance(10);
  assert(!mega::busy && countText("START,")==1);
  command("FEED,7,2,0,0"); advance(1600);
  assert(countText("START,")==2);
  boards[0].external[2]=LOW; advance(2000);
  assert(countText("START,")==3); // Held button creates one physical operation.
  advance(1000); assert(countText("START,")==3);
  boards[0].external[2]=HIGH; advance(60);
  for (unsigned long width : {0UL, 10UL, 39UL, 61UL, 75UL, 89UL, 111UL, 139UL, 161UL, 500UL}) {
    nanoPulse(width); assert(!nano1::running);
  }
  nanoPulse(100,true); assert(!nano1::running);
  nanoPulse(100,false,true); assert(!nano1::running);
  for (unsigned long width : {50UL,100UL,150UL}) {
    nanoPulse(width); assert(nano1::running);
    unsigned long wanted = width==50?600:width==100?1200:2400;
    assert(nano1::runDuration==wanted);
    unsigned long stopAt=nano1::runAt+wanted;
    while(clockMs<=stopAt) { boardIndex=1; nano1::loop(); ++clockMs; }
    assert(!nano1::running && boards[1].levels[2]==LOW && boards[1].levels[3]==LOW);
  }
  // AVR/ESP32 unsigned millis arithmetic must survive rollover.
  clockMs=0xFFFFFFB0UL; nanoPulse(50); assert(nano1::running);
  std::cout << "PASS: mixed simultaneous durations/directions, TTL, busy rejection, physical hold, malformed pulses, rollover\n";
}
