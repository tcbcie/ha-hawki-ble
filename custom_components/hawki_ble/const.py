"""Constants for the Magnus HAWKi (local BLE) integration."""

DOMAIN = "hawki_ble"
MANUFACTURER = "Magnus Monitors"
MODEL = "HAWKi"

# 128-bit service UUID the HAWKi advertises (seen as 00001923-... in its GATT map).
SERVICE_UUID = "00001923-1322-ffdd-3533-886fdadce133"

# Battery: the advert's % maps 2.00-3.20 V. The Magnus app calls 2.74 V "bad";
# warn a little earlier so there is time to get a CR123A.
BATTERY_LOW_V = 2.78

# Firmware the advert decoder has been checked against (advert byte 9).
TESTED_FIRMWARE = (19,)
DATA_FIRMWARE = "acknowledged_firmware"  # entry.data: version the user has accepted
ISSUE_FIRMWARE = "firmware_changed"
DATA_FINGERPRINT = "fingerprint"  # entry.data: last read {version, hash, ...}
DATA_HASH = "acknowledged_hash"  # entry.data: firmware SHA-256 the user has accepted
ISSUE_HASH = "fingerprint_changed"

CONF_LOW_LEVEL = "low_level_pct"  # "Low oil" turns on at or below this level
DEFAULT_LOW_LEVEL = 25

# Options. Lengths are internal tank dimensions in millimetres, volumes in litres.
CONF_SHAPE = "shape"
CONF_OFFSET = "offset_mm"  # sensor to the top of the tank's inside (0 if flush)
CONF_OUTLET = "outlet_mm"  # outlet pipe height above the tank bottom (oil below can't be used)
CONF_LENGTH = "length_mm"
CONF_WIDTH = "width_mm"
CONF_HEIGHT = "height_mm"
CONF_DIAMETER = "diameter_mm"
# "Simple" (linear) mode, as in v0.1.0:
CONF_DEPTH = "usable_depth_mm"  # sensor down to the outlet pipe
CONF_CAPACITY = "capacity_l"  # usable capacity
