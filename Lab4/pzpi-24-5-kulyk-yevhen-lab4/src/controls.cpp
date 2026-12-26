#include "controls.h"

#include "board.h"
#include "web_portal.h"

namespace {

constexpr uint64_t DEBOUNCE_MS = 20;
constexpr uint64_t RESET_HOLD_MS = 5000;
constexpr uint64_t PORTAL_TIME_MS = 300000;
constexpr uint64_t FAST_BLINK_MS = 100;
constexpr uint64_t SLOW_BLINK_MS = 700;

}  // namespace

void Controls::begin() {
    pinMode(board::BUTTON, INPUT_PULLUP);
    pinMode(board::LED, OUTPUT);
}

void Controls::step() {
    const uint64_t now_ms = board::uptimeMs();
    const bool is_pressed = digitalRead(board::BUTTON) == LOW;
    if (is_pressed && !was_pressed_) pressed_ms_ = now_ms;
    const uint64_t held_ms = now_ms - pressed_ms_;
    if (is_pressed && held_ms >= RESET_HOLD_MS) factoryReset(state_, store_);
    if (!is_pressed && was_pressed_ && held_ms >= DEBOUNCE_MS) {
        StateLock lock(state_.mutex);
        state_.portal_until_ms = now_ms + PORTAL_TIME_MS;
    }
    was_pressed_ = is_pressed;
    updateLed(is_pressed);
}

void Controls::updateLed(bool is_pressed) {
    bool is_online;
    {
        StateLock lock(state_.mutex);
        is_online = state_.link == LinkStatus::ONLINE;
    }
    const uint64_t period_ms = is_pressed ? FAST_BLINK_MS : SLOW_BLINK_MS;
    const bool is_blink_on = board::uptimeMs() / period_ms % 2 == 0;
    digitalWrite(board::LED, (is_online && !is_pressed) || is_blink_on);
}
