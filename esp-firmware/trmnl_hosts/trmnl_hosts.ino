/* TRMNL 7.5" (OG) DIY kit: host sheet, rendered on FleetDev.
 * Dumb client: poll /epaper/frame.hash (CRC32 of the frame), fetch and draw
 * only when it changes. Frame = 800x480, 2 bpp, 0 black .. 3 white.
 * Producer: wall-image/epaper_hosts_render.py. Needs Seeed_GFX.
 * Build: arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .
 * PSRAM=opi is required: without it the board crashed and reboot-looped.
 * If upload says "No serial data received": hold the XIAO's tiny B button,
 * press RESET, release B, upload, then press RESET.
 * Stays awake (USB powered); no deep sleep or battery handling yet.
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <esp_rom_crc.h>
#include "TFT_eSPI.h"
#include "secrets.h"

#define FRAME_BYTES 96000
#ifndef POLL_MS
#define POLL_MS (5UL * 60UL * 1000UL)
#endif
#define RETRY_MS 30000UL
#ifndef STALE_MS
#define STALE_MS (30UL * 60UL * 1000UL)  // this long without an answer: say so
#endif

EPaper epaper;
static uint8_t *frame;
static String shown;  // hash of the frame on the panel

static String url(const char *path) {
  return String("http://") + IMAGE_API_HOST + ":" + IMAGE_API_PORT + path;
}

static bool wifiUp() {
  if (WiFi.status() == WL_CONNECTED) return true;
  WiFi.mode(WIFI_STA);
  WiFi.begin(FLEET_WALL_WIFI_SSID, FLEET_WALL_WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) delay(250);
  Serial.printf("wifi %s %s\n", WiFi.status() == WL_CONNECTED ? "up" : "FAILED",
                WiFi.localIP().toString().c_str());
  return WiFi.status() == WL_CONNECTED;
}

static bool fetchFrame() {
  HTTPClient http;
  http.begin(url("/epaper/frame.bin"));
  http.setTimeout(10000);
  bool ok = false;
  if (http.GET() == 200 && http.getSize() == FRAME_BYTES)
    ok = http.getStreamPtr()->readBytes(frame, FRAME_BYTES) == FRAME_BYTES;
  http.end();
  return ok;
}

// false = something failed, retry sooner. The panel keeps its last image.
static bool poll() {
  if (!wifiUp()) return false;
  HTTPClient http;
  http.begin(url("/epaper/frame.hash"));
  http.setTimeout(5000);
  int code = http.GET();
  String hash = code == 200 ? http.getString() : String();
  http.end();
  if (code != 200) {
    Serial.printf("hash: HTTP %d\n", code);
    return false;
  }
  if (hash == shown) return true;
  if (!fetchFrame()) {
    Serial.println("frame: fetch failed");
    return false;
  }
  char crc[9];
  snprintf(crc, sizeof(crc), "%08lx", (unsigned long)esp_rom_crc32_le(0, frame, FRAME_BYTES));
  if (hash != crc) {
    Serial.printf("CRC BAD got %s want %s\n", crc, hash.c_str());
    return false;
  }
  for (int y = 0; y < 480; y++)
    for (int x = 0; x < 800; x++)
      epaper.drawPixel(x, y, (frame[y * 200 + x / 4] >> (6 - 2 * (x % 4))) & 3);
  epaper.update();
  shown = hash;
  Serial.printf("drew %s\n", crc);
  return true;
}

// Overlays a banner on the last frame. Only possible once a frame has been
// drawn since boot; after a restart during an outage the panel is left alone.
static void showNoContact() {
  epaper.fillRect(150, 200, 500, 80, TFT_GRAY_0);
  epaper.setTextColor(TFT_GRAY_3);
  epaper.drawCentreString("NO CONTACT WITH FLEETDEV", 400, 214, 4);
  epaper.drawCentreString("over 30 minutes - these values are old", 400, 250, 2);
  epaper.update();
  shown = "";  // redraw the table as soon as a frame arrives again
  Serial.println("stale banner");
}

void setup() {
  Serial.begin(115200);
  frame = (uint8_t *)ps_malloc(FRAME_BYTES);
  Serial.printf("psram %u free, frame %s\n", (unsigned)ESP.getFreePsram(), frame ? "ok" : "FAILED");
  epaper.begin();
  // Same start-up order as the library's 4-grey example.
  epaper.fillScreen(TFT_WHITE);
  epaper.update();
  epaper.initGrayMode(GRAY_LEVEL4);
}

void loop() {
  static uint32_t next = 0, lastOk = 0;
  static bool warned = false;
  if ((int32_t)(millis() - next) >= 0) {
    bool ok = frame && poll();
    if (ok) {
      lastOk = millis();
      warned = false;
    } else if (!warned && shown.length() && millis() - lastOk >= STALE_MS) {
      showNoContact();
      warned = true;
    }
    next = millis() + (ok ? POLL_MS : RETRY_MS);
  }
  delay(100);
}
