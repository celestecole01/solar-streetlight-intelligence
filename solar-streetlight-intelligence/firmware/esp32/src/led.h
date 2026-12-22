#pragma once
void ledBegin();
void ledSetPercent(float pct);   // 0..100, already safety-limited by ssi_decide_pwm
