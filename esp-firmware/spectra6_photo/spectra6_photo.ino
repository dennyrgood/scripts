/*
 * Show one photo, built into the firmware, on the 13.3" Spectra 6 + EE02.
 *
 *   ../../wall-image/venv/bin/python3 convert.py <photo>
 *   arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi,PartitionScheme=default_8MB .
 */
#include "TFT_eSPI.h"
#include "photo.h"

EPaper epaper;

void setup()
{
    Serial.begin(115200);
    delay(3000);
    Serial.println("begin");
    epaper.begin();

    const int w = epaper.width(), h = epaper.height();
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x += 2) {
            const uint8_t b = PHOTO[(y * w + x) / 2];
            epaper.drawPixel(x, y, b >> 4);
            epaper.drawPixel(x + 1, y, b & 0x0F);
        }

    Serial.println("update start");
    const uint32_t t0 = millis();
    epaper.update();
    Serial.printf("update done in %lu ms\n", millis() - t0);
    epaper.sleep();
}

void loop()
{
    delay(5000);
    Serial.println("idle");
}
