/* Second TRMNL 7.5" kit as a USB-powered git panel: shows fleet-git-check, drawn
 * on FleetDev (wall-image/gitpanel.sh). Always awake, no battery. Asks for a new
 * frame every few seconds and redraws only when it changed.
 * Keys (EE04, active low): GPIO2 (KEY1) = pull the fleet, GPIO3 (KEY2) = check now.
 * Build: arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <esp_rom_crc.h>
#include "TFT_eSPI.h"
#include "secrets.h"

#define FRAME_BYTES 96000
#define POLL_MS 5000
#define LOST_MS (5UL * 60UL * 1000UL)  // no answer this long: say so
#define KEY_PULL 2
#define KEY_CHECK 3
#define KEY_PULL2 5  // KEY3: a second pull key

EPaper epaper;
static uint8_t *frame;
static String shown;          // hash of the frame on the screen
static bool grayReady = false;
static bool lostShown = false;
static uint32_t lastPoll = 0, lastGood = 0;

// A press is remembered by an interrupt, so one that lands during a redraw or a
// slow request is acted on afterwards instead of being lost.
static const int KEYS[] = {KEY_PULL, KEY_CHECK, KEY_PULL2};
static volatile bool latched[3];
static volatile uint32_t lastEdge[3];
static void IRAM_ATTR onKey(void *arg) {
  int i = (int)(intptr_t)arg;
  uint32_t now = millis();
  if (digitalRead(KEYS[i]) == LOW && now - lastEdge[i] > 150) latched[i] = true;
  lastEdge[i] = now;
}
static bool pressed(int i) {
  if (!latched[i]) return false;
  latched[i] = false;
  Serial.printf("key %d pressed\n", i + 1);
  return true;
}

static String url(const char *path) {
  return String("http://") + IMAGE_API_HOST + ":" + IMAGE_API_PORT + path;
}

static bool post(const char *path) {
  HTTPClient http;
  http.begin(url(path));
  http.setTimeout(5000);
  int code = http.POST("");
  http.end();
  Serial.printf("POST %s -> %d\n", path, code);
  return code == 200;
}

// Set again after every redraw: the display start-up can take these pins over.
static void setupKeys() {
  for (int i = 0; i < 3; i++) {
    pinMode(KEYS[i], INPUT_PULLUP);
    attachInterruptArg(KEYS[i], onKey, (void *)(intptr_t)i, FALLING);
  }
}

static void draw(bool lost) {
  if (!grayReady) {
    epaper.begin();
    // Same start-up order as the library's 4-grey example.
    epaper.fillScreen(TFT_WHITE);
    epaper.update();
    epaper.initGrayMode(GRAY_LEVEL4);
    grayReady = true;
  }
  for (int y = 0; y < 480; y++)
    for (int x = 0; x < 800; x++)
      epaper.drawPixel(x, y, (frame[y * 200 + x / 4] >> (6 - 2 * (x % 4))) & 3);
  if (lost) {
    epaper.fillRect(150, 200, 500, 80, TFT_GRAY_0);
    epaper.setTextColor(TFT_GRAY_3);
    epaper.drawCentreString("NO CONTACT WITH FLEETDEV", 400, 214, 4);
    epaper.drawCentreString("these values are old", 400, 250, 2);
  }
  epaper.update();
  setupKeys();
}

static void poll() {
  if (WiFi.status() != WL_CONNECTED) return;
  HTTPClient http;
  http.begin(url("/git/frame.hash"));
  http.setTimeout(5000);
  String hash = http.GET() == 200 ? http.getString() : String();
  http.end();
  if (!hash.length()) return;
  lastGood = millis();
  if (hash == shown && !lostShown) return;

  http.begin(url("/git/frame.bin"));
  http.setTimeout(10000);
  bool ok = false;
  if (http.GET() == 200 && http.getSize() == FRAME_BYTES)
    ok = http.getStreamPtr()->readBytes(frame, FRAME_BYTES) == FRAME_BYTES;
  http.end();
  char crc[9];
  snprintf(crc, sizeof(crc), "%08lx", (unsigned long)esp_rom_crc32_le(0, frame, FRAME_BYTES));
  if (!ok || hash != crc) return;  // try again next poll
  draw(false);
  shown = hash;
  lostShown = false;
  Serial.println("drew");
}

void setup() {
  Serial.begin(115200);
  frame = (uint8_t *)ps_malloc(FRAME_BYTES);
  setupKeys();
  WiFi.mode(WIFI_STA);
  WiFi.begin(FLEET_WALL_WIFI_SSID, FLEET_WALL_WIFI_PASS);
}

void loop() {
  bool pull1 = pressed(0), pull3 = pressed(2);
  if (pull1 || pull3) post("/git/pull");
  if (pressed(1)) post("/git/check");
  if (frame && millis() - lastPoll >= POLL_MS) {
    lastPoll = millis();
    // A dropped link must not stay dropped: redo the join every 30 s until it holds.
    static uint32_t lastJoin = 0;
    if (WiFi.status() != WL_CONNECTED && millis() - lastJoin > 30000) {
      lastJoin = millis();
      WiFi.disconnect();
      WiFi.begin(FLEET_WALL_WIFI_SSID, FLEET_WALL_WIFI_PASS);
    }
    poll();
    if (shown.length() && !lostShown && millis() - lastGood > LOST_MS) {
      draw(true);
      lostShown = true;
    }
  }
  delay(20);
}
