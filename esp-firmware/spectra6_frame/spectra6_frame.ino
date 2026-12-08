/* 13.3" Spectra 6 photo frame on EE02: fetches pictures from wall_server.py on
 * FleetDev (/frame13/*, filled by wall-image/frame13_sync.py), then deep sleeps
 * until the server's next change time or a key press. Works on USB or battery.
 *
 * Keys: KEY1 hold/resume (LED blinks twice when held, once when resumed),
 * KEY2 previous, KEY3 next. A press wakes the board; presses are ignored while it is
 * busy (about 30 s for a redraw). RESET redraws, moving on unless held.
 *
 * Each request carries the battery voltage (&mv=, in wall_server.log).
 *
 * Needs Seeed_GFX and secrets.h (see secrets.h.example).
 * Build: arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .
 * Uploading: asleep, the board has no USB port. Press RESET and upload within
 * AWAKE_AFTER_RESET_S of the redraw finishing. If that fails: hold the XIAO's
 * tiny B button, press RESET, release B, upload, then press RESET.
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <esp_rom_crc.h>
#include <esp_sleep.h>
#include <driver/gpio.h>
#include <driver/rtc_io.h>
#include "TFT_eSPI.h"
#include "secrets.h"

#define FRAME_BYTES 960000  // 1200 x 1600, 4 bits per pixel
#define RETRY_S 3600UL
#define AWAKE_AFTER_RESET_S 20
// EE02 schematic: pulled up to 3V3, low when pressed
#define KEY_HOLD 2  // KEY1
#define KEY_PREV 3  // KEY2
#define KEY_NEXT 5  // KEY3
#define BAT_ADC 1
#define BAT_ADC_EN 6

static const int KEYS[] = {KEY_PREV, KEY_NEXT, KEY_HOLD};
// switched off and held through deep sleep: panel power, battery divider
static const gpio_num_t OFF_IN_SLEEP[] = {(gpio_num_t)TFT_ENABLE, (gpio_num_t)BAT_ADC_EN};

EPaper epaper;
static uint8_t *frame;
RTC_DATA_ATTR static char shownHash[9] = "";  // survives deep sleep, not RESET
static bool held = false;
static uint32_t sleepS = RETRY_S;

static String url(const String &path) {
  return String("http://") + IMAGE_API_HOST + ":" + IMAGE_API_PORT + path;
}

static int batteryMillivolts() {
  pinMode(BAT_ADC_EN, OUTPUT);
  analogSetPinAttenuation(BAT_ADC, ADC_11db);
  digitalWrite(BAT_ADC_EN, HIGH);
  delay(10);
  uint32_t mv = 0;
  for (int i = 0; i < 30; i++) mv += analogReadMilliVolts(BAT_ADC);
  digitalWrite(BAT_ADC_EN, LOW);
  return mv / 30 * 2;  // 10K/10K divider
}

static bool wifiUp() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(FLEET_WALL_WIFI_SSID, FLEET_WALL_WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(250);
  return WiFi.status() == WL_CONNECTED;
}

static void draw() {
  epaper.begin();
  for (int y = 0; y < 1600; y++)
    for (int x = 0; x < 1200; x += 2) {
      const uint8_t b = frame[(y * 1200 + x) / 2];
      epaper.drawPixel(x, y, b >> 4);
      epaper.drawPixel(x + 1, y, b & 0x0F);
    }
  uint32_t t0 = millis();
  epaper.update();  // wakes the panel and puts it back to sleep
  // about 30000 ms is normal; about 2400 means the panel is not answering
  Serial.printf("drew in %lu ms\n", millis() - t0);
}

// go: auto, next, prev or hold -- the server decides which picture that means.
static bool show(const char *go, int mv) {
  if (!wifiUp()) {
    Serial.println("wifi FAILED");
    return false;
  }
  HTTPClient http;
  http.begin(url(String("/frame13/frame.hash?go=") + go + "&mv=" + mv));
  http.setTimeout(10000);
  const char *wanted[] = {"X-Sleep-Seconds", "X-Held"};
  http.collectHeaders(wanted, 2);
  int code = http.GET();
  if (code != 200) {
    Serial.printf("hash: HTTP %d\n", code);
    http.end();
    return false;
  }
  uint32_t seconds = http.header("X-Sleep-Seconds").toInt();
  held = http.header("X-Held").toInt() == 1;
  String hash = http.getString();
  http.end();
  if (seconds) sleepS = seconds;
  if (hash == shownHash) return true;  // held, or only one picture

  frame = (uint8_t *)ps_malloc(FRAME_BYTES);
  if (!frame) {
    Serial.println("no PSRAM: build with PSRAM=opi");
    return false;
  }
  http.begin(url("/frame13/frame.bin"));
  http.setTimeout(10000);
  bool ok = false;
  if (http.GET() == 200 && http.getSize() == FRAME_BYTES)
    ok = http.getStreamPtr()->readBytes(frame, FRAME_BYTES) == FRAME_BYTES;
  http.end();
  char crc[9];
  snprintf(crc, sizeof(crc), "%08lx", (unsigned long)esp_rom_crc32_le(0, frame, FRAME_BYTES));
  if (!ok || hash != crc) {
    Serial.println("frame: fetch or CRC failed");
    return false;
  }
  draw();
  strlcpy(shownHash, crc, sizeof(shownHash));
  return true;
}

static void blink(int times) {
  for (int i = 0; i < times; i++) {
    digitalWrite(LED_BUILTIN, LOW);
    delay(200);
    digitalWrite(LED_BUILTIN, HIGH);
    delay(200);
  }
}

static void deepSleep() {
  // Let go of the display's data pins before cutting its power: on the TRMNL
  // board this stopped a drain in sleep (trmnl_hosts.ino). Not yet measured here.
  const int bus[] = {TFT_SCLK, TFT_MOSI, TFT_CS, TFT_CS1, TFT_DC, TFT_RST, TFT_BUSY};
  for (int pin : bus) pinMode(pin, INPUT);
  for (gpio_num_t pin : OFF_IN_SLEEP) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    gpio_hold_en(pin);
  }
  gpio_deep_sleep_hold_en();

  // A key still down would wake the board at once; leave out one that is stuck.
  uint64_t mask = 0;
  uint32_t t0 = millis();
  for (int pin : KEYS) {
    while (digitalRead(pin) == LOW && millis() - t0 < 5000) delay(10);
    if (digitalRead(pin) == HIGH) mask |= 1ULL << pin;
  }
  if (mask) esp_sleep_enable_ext1_wakeup(mask, ESP_EXT1_WAKEUP_ANY_LOW);
  esp_sleep_enable_timer_wakeup((uint64_t)sleepS * 1000000ULL);
  esp_deep_sleep_start();
}

void setup() {
  const esp_sleep_wakeup_cause_t cause = esp_sleep_get_wakeup_cause();
  const char *go = "auto";
  if (cause == ESP_SLEEP_WAKEUP_EXT1) {
    const uint64_t pins = esp_sleep_get_ext1_wakeup_status();
    if (pins & (1ULL << KEY_PREV)) go = "prev";
    else if (pins & (1ULL << KEY_NEXT)) go = "next";
    else go = "hold";
  }
  Serial.begin(115200);
  for (gpio_num_t pin : OFF_IN_SLEEP) gpio_hold_dis(pin);  // held while asleep
  for (int pin : KEYS) {
    rtc_gpio_deinit((gpio_num_t)pin);  // back from wake-up duty
    pinMode(pin, INPUT_PULLUP);
  }
  pinMode(LED_BUILTIN, OUTPUT);
  const int mv = batteryMillivolts();  // before Wi-Fi loads the battery

  digitalWrite(LED_BUILTIN, LOW);  // on while working
  const bool ok = show(go, mv);    // on failure the panel keeps its picture
  digitalWrite(LED_BUILTIN, HIGH);
  if (!ok) sleepS = RETRY_S;
  else if (!strcmp(go, "hold")) blink(held ? 2 : 1);

  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  Serial.printf("battery %d mV; sleeping %lu s\n", mv, (unsigned long)sleepS);
  const bool reset = cause != ESP_SLEEP_WAKEUP_TIMER && cause != ESP_SLEEP_WAKEUP_EXT1;
  if (reset) delay(AWAKE_AFTER_RESET_S * 1000UL);  // window for an upload
  Serial.flush();
  deepSleep();
}

void loop() {}
