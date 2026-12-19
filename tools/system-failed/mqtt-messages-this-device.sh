#!/usr/bin/env bash
source /opt/server-tools/lib/mqtt.sh
mqtt_load_config && mosquitto_sub \
  -h "$MQTT_HOST" \
  -p "$MQTT_PORT" \
  -u "$MQTT_USER" \
  -P "$MQTT_PASSWORD" \
  -t "home/device/server-tools/+/+/$(hostname -f)" \
  -v -C 10
