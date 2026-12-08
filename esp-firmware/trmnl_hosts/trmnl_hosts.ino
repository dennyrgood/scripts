/* TRMNL 7.5" (OG) DIY kit: host sheet, rendered on FleetDev, on battery.
 * Wake, fetch /epaper/frame.bin (800x480, 2 bpp, 0 black .. 3 white), add the
 * battery level, draw, deep sleep until 08:00 (the server says how long; see
 * EPAPER_WAKE_HOUR in wall_server.py). RESET fetches immediately.
 * Producer: wall-image/epaper_hosts_render.py. Needs Seeed_GFX.
 * Build: arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .
 * PSRAM=opi is required: without it the board crashed and reboot-looped.
 * Uploading: asleep, the board has no USB port. Press RESET and upload within
 * AWAKE_AFTER_RESET_S. If that fails: hold the XIAO's tiny B button, press
 * RESET, release B, upload, then press RESET.
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <FFat.h>  // the board's default partitions are FAT
#include <esp_rom_crc.h>
#include <esp_sleep.h>
#include <driver/gpio.h>
#include "TFT_eSPI.h"
#include "secrets.h"

#define FRAME_BYTES 96000
#ifndef SLEEP_S
#define SLEEP_S (24UL * 3600UL)
#endif
#ifndef RETRY_S
#define RETRY_S 3600UL
#endif
#define RETRIES 3  // failed hourly tries before the NO CONTACT banner
#define AWAKE_AFTER_RESET_S 20
#define LOW_PERCENT 20
#define FRAME_FILE "/frame.bin"

EPaper epaper;
static uint8_t *frame;
RTC_DATA_ATTR static int failures = 0;  // survives deep sleep, not RESET
static uint32_t serverSleep = 0;        // seconds to the next wake, from server

// Switched off and held through deep sleep: the library turns the display's
// power (TFT_ENABLE) on and never off again; 6 powers the battery divider.
static const gpio_num_t OFF_IN_SLEEP[] = {(gpio_num_t)TFT_ENABLE, GPIO_NUM_6};

static void powerDown() {
  // Let go of the display's data pins before cutting its power. Without this the
  // battery drained in sleep (about 100 mV a day); with it, flat (2026-12-08).
  const int bus[] = {TFT_SCLK, TFT_MOSI, TFT_CS, TFT_DC, TFT_RST, TFT_BUSY};
  for (int pin : bus) pinMode(pin, INPUT);
  for (gpio_num_t pin : OFF_IN_SLEEP) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    gpio_hold_en(pin);
  }
  gpio_deep_sleep_hold_en();
}

static String url(const char *path) {
  return String("http://") + IMAGE_API_HOST + ":" + IMAGE_API_PORT + path;
}

// Battery sense per Seeed's cookbook for this kit: GPIO1 = ADC, GPIO6 powers the
// divider.
static float batteryVolts() {
  pinMode(6, OUTPUT);
  analogSetPinAttenuation(1, ADC_11db);
  digitalWrite(6, HIGH);
  delay(10);
  uint32_t mv = 0;
  for (int i = 0; i < 30; i++) mv += analogReadMilliVolts(1);
  digitalWrite(6, LOW);
  return mv / 30 * 2.0f / 1000.0f;
}

// Rough lithium-cell curve; an estimate, and high while on USB.
static int batteryPercent(float v) {
  const float volts[] = {3.30, 3.60, 3.70, 3.75, 3.80, 3.90, 4.00, 4.15};
  const int pct[] = {0, 10, 20, 35, 50, 65, 80, 100};
  if (v <= volts[0]) return 0;
  for (int i = 1; i < 8; i++)
    if (v < volts[i])
      return pct[i - 1] + (v - volts[i - 1]) / (volts[i] - volts[i - 1]) * (pct[i] - pct[i - 1]);
  return 100;
}

static bool fetchFrame(float volts) {
  WiFi.mode(WIFI_STA);
  WiFi.begin(FLEET_WALL_WIFI_SSID, FLEET_WALL_WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(250);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("wifi FAILED");
    return false;
  }
  HTTPClient http;
  http.begin(url("/epaper/frame.hash"));
  http.setTimeout(5000);
  // The battery reading rides along; wall_server records it.
  http.addHeader("X-Battery-mV", String((int)(volts * 1000)));
  http.addHeader("X-Battery-Pct", String(batteryPercent(volts)));
  const char *wanted[] = {"X-Sleep-Seconds"};
  http.collectHeaders(wanted, 1);
  int code = http.GET();
  serverSleep = code == 200 ? http.header("X-Sleep-Seconds").toInt() : 0;
  String hash = code == 200 ? http.getString() : String();
  http.end();
  if (code != 200) {
    Serial.printf("hash: HTTP %d\n", code);
    return false;
  }
  http.begin(url("/epaper/frame.bin"));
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
  return true;
}

// The last good frame is kept in flash so the banner can be drawn over it.
static void saveFrame() {
  File f = FFat.open(FRAME_FILE, "w");
  if (f) f.write(frame, FRAME_BYTES);
  if (f) f.close();
}

static bool loadFrame() {
  File f = FFat.open(FRAME_FILE, "r");
  bool ok = f && f.read(frame, FRAME_BYTES) == FRAME_BYTES;
  if (f) f.close();
  return ok;
}

static void draw(float volts, bool noContact) {
  epaper.begin();
  // Same start-up order as the library's 4-grey example.
  epaper.fillScreen(TFT_WHITE);
  epaper.update();
  epaper.initGrayMode(GRAY_LEVEL4);
  for (int y = 0; y < 480; y++)
    for (int x = 0; x < 800; x++)
      epaper.drawPixel(x, y, (frame[y * 200 + x / 4] >> (6 - 2 * (x % 4))) & 3);

  // Battery, in the gap between the footer and the "as of" stamp.
  int pct = batteryPercent(volts);
  char text[40];
  if (pct <= LOW_PERCENT) {
    snprintf(text, sizeof(text), "CHARGE BATTERY %d%%", pct);
    epaper.fillRect(430, 458, 200, 22, TFT_GRAY_0);
    epaper.setTextColor(TFT_GRAY_3);
  } else {
    snprintf(text, sizeof(text), "battery %d%%  %.2fV", pct, volts);
    epaper.setTextColor(TFT_GRAY_0);
  }
  epaper.drawCentreString(text, 530, 461, 2);

  if (noContact) {
    epaper.fillRect(150, 200, 500, 80, TFT_GRAY_0);
    epaper.setTextColor(TFT_GRAY_3);
    epaper.drawCentreString("NO CONTACT WITH FLEETDEV", 400, 214, 4);
    epaper.drawCentreString("these values are old", 400, 250, 2);
  }
  epaper.update();  // leaves the panel in its own sleep mode
}

void setup() {
  bool reset = esp_sleep_get_wakeup_cause() != ESP_SLEEP_WAKEUP_TIMER;
  Serial.begin(115200);
  for (gpio_num_t pin : OFF_IN_SLEEP) gpio_hold_dis(pin);  // held while asleep
  float volts = batteryVolts();  // before Wi-Fi loads the battery
  frame = (uint8_t *)ps_malloc(FRAME_BYTES);
  if (!FFat.begin(true)) Serial.println("FFat mount FAILED");

  uint32_t sleepFor = SLEEP_S;
  if (frame && fetchFrame(volts)) {
    failures = 0;
    saveFrame();
    draw(volts, false);
    Serial.println("drew");
#ifndef TEST_BUILD
    if (serverSleep) sleepFor = serverSleep;
#endif
  } else if (++failures <= RETRIES) {
    sleepFor = RETRY_S;  // the panel keeps its last image
    Serial.printf("failed %d, retrying later\n", failures);
  } else if (frame && loadFrame()) {
    draw(volts, true);
    Serial.println("stale banner");
    failures = 0;
  }
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  Serial.printf("battery %.2f V; sleeping %lu s\n", volts, (unsigned long)sleepFor);

  if (reset) delay(AWAKE_AFTER_RESET_S * 1000UL);  // window for an upload
  Serial.flush();
  esp_sleep_enable_timer_wakeup((uint64_t)sleepFor * 1000000ULL);
  powerDown();
  esp_deep_sleep_start();
}

void loop() {}
