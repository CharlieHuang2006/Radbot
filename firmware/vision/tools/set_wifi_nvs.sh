#!/bin/bash
# set_wifi_nvs.sh — 把 Wi-Fi 直接写进 VISION（S2 mini）的 NVS 分区，不需要 USB-TTL 小板。
# 用法：S2 进下载模式（按住 BOOT 点 RST），插 Mac，然后在终端运行：
#   bash esp32/vision_uvc/tools/set_wifi_nvs.sh
# 密码只在你的终端里输入，不回显；临时文件写完即删。
# 分区：nvs @ 0x9000，24K（build_s2 分区表）；命名空间 "wifi"，键 ssid / pass（见 main/wifi_stream.c nvs_load）。
set -euo pipefail
PORT="${PORT:-/dev/cu.usbmodem01}"
PY=~/.espressif/python_env/idf5.3_py3.14_env/bin/python
GEN=~/esp/esp-idf/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py
ET=~/Library/Arduino15/packages/esp32/tools/esptool_py/5.3.1/esptool

[ -e "$PORT" ] || { echo "没找到 $PORT：S2 要先进下载模式（按住 BOOT，点一下 RST）"; exit 1; }
read -r -p "Wi-Fi 名称 [round3forusaandelon2G]: " SSID; SSID="${SSID:-round3forusaandelon2G}"
read -r -s -p "Wi-Fi 密码（不显示）: " PASS; echo
case "$SSID$PASS" in *,*|*\"*) echo "名称或密码里有逗号/引号，这个脚本处理不了，改用串口 wifi 命令"; exit 1;; esac

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
printf 'key,type,encoding,value\nwifi,namespace,,\nssid,data,string,%s\npass,data,string,%s\n' "$SSID" "$PASS" > "$TMP/wifi.csv"
"$PY" "$GEN" generate "$TMP/wifi.csv" "$TMP/nvs.bin" 0x6000 >/dev/null
"$ET" --chip esp32s2 --port "$PORT" --before no-reset --after hard-reset write-flash 0x9000 "$TMP/nvs.bin" | grep -E "Wrote|verified|rror"
echo "完成。S2 重启后自动连 \"$SSID\"。若没重启，点一下 RST。"
