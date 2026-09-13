#pragma once
// Host-only Arduino shim. Firmware is included unchanged by firmware_test.cpp.
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>
using byte = unsigned char;
constexpr int LOW = 0, HIGH = 1, INPUT = 0, OUTPUT = 1, INPUT_PULLUP = 2;
struct Board { int modes[64] = {}; int levels[64] = {}; int external[64];
  Board() { for (auto &v : external) v = HIGH; }
};
inline Board boards[4];
inline int boardIndex = 0;
inline unsigned long clockMs = 0;
inline unsigned long millis() { return clockMs; }
inline void pinMode(int pin, int mode) { boards[boardIndex].modes[pin] = mode; }
inline void digitalWrite(int pin, int value) { boards[boardIndex].levels[pin] = value; }
inline int digitalRead(int pin) { return boards[boardIndex].external[pin]; }
struct MockSerial {
  std::string input, output;
  void begin(int) {}
  int available() { return (int)input.size(); }
  char read() { char v = input.front(); input.erase(0, 1); return v; }
  void print(const char *v) { output += v; }
  void print(char v) { output += v; }
  template<typename T> void print(T v) { output += std::to_string(v); }
  void println() { output += '\n'; }
  template<typename T> void println(T v) { print(v); println(); }
};
inline MockSerial Serial;
