/*
 * Wiring check for the 13.3" Spectra 6 + EE02: six colour squares and two
 * big words, covering both halves of the panel. Draws once.
 *
 * Build: arduino-cli compile -u -p <port> -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .
 */
#include "TFT_eSPI.h"

EPaper epaper;

void setup()
{
    Serial.begin(115200);
    delay(3000);
    Serial.println("begin");
    epaper.begin();

    const int w = epaper.width(), h = epaper.height();
    const uint16_t colors[] = {TFT_BLACK, TFT_RED, TFT_YELLOW, TFT_GREEN, TFT_BLUE, TFT_WHITE};

    epaper.fillScreen(TFT_WHITE);
    epaper.setTextColor(TFT_BLACK);
    epaper.setTextSize(6);
    epaper.drawCentreString("EXTENSION", w / 2, 100, 4);
    epaper.drawCentreString("OK", w / 2, 300, 4);

    for (int i = 0; i < 6; i++) {
        const int x = 100 + (i % 2) * 550, y = 540 + (i / 2) * 340;
        epaper.fillRect(x, y, 450, 290, colors[i]);
        epaper.drawRect(x, y, 450, 290, TFT_BLACK);
    }
    for (int i = 0; i < 4; i++)
        epaper.drawRect(i, i, w - 2 * i, h - 2 * i, TFT_BLACK);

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
