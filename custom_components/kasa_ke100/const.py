"""Constants for the Kasa KE100 cloud integration."""

DOMAIN = "kasa_ke100"

CONF_TERMINAL = "terminal_uuid"
CONF_TOKEN = "token"
CONF_PREFIX = "name_prefix"

DEFAULT_SCAN_INTERVAL = 180  # seconds; the shadow only changes every few minutes

# App identity (identifies the Kasa app, not the user) and signing keys, public from
# piekstra/tplink-cloud-api and matching the APK. See docs/kasa-app-analyse.md.
APP_TYPE = "Kasa_Android_Mix"
APP_VER = "3.4.451"
ACCESS_KEY = "e37525375f8845999bcc56d5e6faa76d"
SECRET_KEY = "314bc6700b3140ca80bc655e527cb062"
SIGNING_TS = "9999999999"

STATUS_HOST = "https://n-wap.tplinkcloud.com"
DISCOVERY_HOST = "https://n-wap.i.tplinkcloud.com"
STATUS_PATH = "/api/v2/account/getAccountStatusAndUrl"
LOGIN_PATH = "/api/v2/account/login"
DISCOVERY_PATH = "/api/v2/common/getAppServiceUrlByCloudUserName"
APP_SERVICE = "nbu.iot-app-server.app-v2"

ALLOWED_HOST_SUFFIXES = (".tplinknbu.com", ".tplinkcloud.com")

MODEL_HUB = "KH100"
MODEL_TRV = "KE100"

# Every login sends the account owner a security email, so never more often than this.
RELOGIN_COOLDOWN = 3600  # seconds

# Shadow desired fields: the device only applies a setpoint when all three are present
# (target_temp alone is stored but ignored). See docs/kasa-app-analyse.md.
FIELD_TARGET = "target_temp"
FIELD_UNIT = "temp_unit"
FIELD_FROST = "frost_protection_on"
UNIT_CELSIUS = "celsius"

MIN_TEMP_FALLBACK = 5.0
MAX_TEMP_FALLBACK = 30.0
TEMP_STEP = 0.5
