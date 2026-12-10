# Chick brooder controller - simple version (no humidity sensor)
import machine
import time
import onewire
import ds18x20
from lcd1602 import LCD

# ======================= PINS =======================
PIN_LCD_SCL = 26
PIN_LCD_SDA = 27
PIN_DS18B20 = 4
PIN_GAS     = 34     # gas sensor AO (analog out) - NOT the DO pin
PIN_GAS_DO  = 25     # gas sensor DO (digital out), on its own GPIO
PIN_POT     = 35     # setpoint potentiometer wiper
PIN_HEATER  = 15
PIN_FAN     = 17
PIN_BUZZER  = 13

# ======================= SETTINGS =======================
SET_MIN_C, SET_MAX_C = 20.0, 38.0
SET_STEP_C           = 0.5
TEMP_ALARM_C         = 35.0     # buzzer above this
TEMP_ALARM_CLEAR_C   = 34.5     # buzzer stops below this
HEAT_BAND_C          = 2.0      # full heat when 2 C under setpoint
FAN_ON_ABOVE_SET     = 1.0
FAN_OFF_ABOVE_SET    = 0.3

# GAS SENSOR SETTINGS
GAS_SCALE = 2.0         # 2.0 assumes a 2:1 voltage divider between AO and the ESP32 pin
GAS_ON_V  = 1.0
GAS_OFF_V = 0.8
GAS_WARMUP_S = 60       # use 60+ on real hardware
GAS_DO_ACTIVE_LOW = True  # most MQ modules pull DO LOW when gas is detected

SELF_TEST = True        # spin the fan for 2 s at boot to prove the wiring

# ======================= HARDWARE =======================
lcd = LCD(scl=PIN_LCD_SCL, sda=PIN_LCD_SDA)

ow = onewire.OneWire(machine.Pin(PIN_DS18B20))
ds = ds18x20.DS18X20(ow)
roms = ds.scan()
rom = roms[0] if roms else None

gas_adc = machine.ADC(machine.Pin(PIN_GAS))
gas_adc.atten(machine.ADC.ATTN_11DB)
try:
    gas_adc.width(machine.ADC.WIDTH_12BIT)
except AttributeError:
    pass

gas_do_pin = machine.Pin(PIN_GAS_DO, machine.Pin.IN)

pot_adc = machine.ADC(machine.Pin(PIN_POT))
pot_adc.atten(machine.ADC.ATTN_11DB)

buzzer = machine.Pin(PIN_BUZZER, machine.Pin.OUT)


class PwmOut:
    """PWM output taking 0.0-1.0; works on old and new MicroPython."""
    def __init__(self, pin, freq=1000):
        self.pwm = machine.PWM(machine.Pin(pin), freq=freq)
        self.frac = 0
        self.set(0)

    def set(self, frac):
        frac = max(0.0, min(1.0, frac))
        self.frac = frac
        if hasattr(self.pwm, "duty_u16"):
            self.pwm.duty_u16(int(frac * 65535))
        else:
            self.pwm.duty(int(frac * 1023))


heater = PwmOut(PIN_HEATER)
fan = PwmOut(PIN_FAN)


def show(line1, line2):
    lcd.move_to(0, 0)
    lcd.write(line1[:16] + " " * (16 - len(line1[:16])))
    lcd.move_to(0, 1)
    lcd.write(line2[:16] + " " * (16 - len(line2[:16])))


# ======================= SENSORS =======================
temp = None
conv_start = None
last_good = time.ticks_ms()
gas_raw = 0


def update_temp(now):
    """Non-blocking DS18B20 read."""
    global temp, conv_start, last_good
    if rom is None:
        temp = None
        return
    if conv_start is None:
        try:
            ds.convert_temp()
            conv_start = now
        except Exception:
            temp = None
    elif time.ticks_diff(now, conv_start) >= 800:
        conv_start = None
        try:
            v = ds.read_temp(rom)
            if v != 85.0 and v > -50:      # 85.0 = power-on value, not a real reading
                temp = v
                last_good = now
        except Exception:
            pass
    if time.ticks_diff(now, last_good) > 10000:
        temp = None


def read_gas_v():
    global gas_raw

    samples = []
    for _ in range(20):
        samples.append(gas_adc.read())
        time.sleep_ms(2)

    gas_raw = sum(samples) / len(samples)

    # Convert ADC reading to ESP32 input voltage
    if hasattr(gas_adc, "read_uv"):
        voltage = sum(gas_adc.read_uv() for _ in range(5)) / 5 / 1000000
    else:
        voltage = (gas_raw / 4095.0) * 3.3

    # Calculate original sensor output voltage
    return voltage * GAS_SCALE


def read_setpoint():
    raw = sum(pot_adc.read() for _ in range(8)) / 8
    sp = SET_MIN_C + (raw / 4095) * (SET_MAX_C - SET_MIN_C)
    return round(sp / SET_STEP_C) * SET_STEP_C


# ======================= BUZZER =======================
beeps_left = 0
beep_start = 0


def update_buzzer(now, hot, new_alert):
    """Overheating: fast continuous beeping until temp < TEMP_ALARM_CLEAR_C.
    Any other new alert: 3 short beeps, then silent."""
    global beeps_left, beep_start
    if new_alert:
        beeps_left = 3
        beep_start = now
    if hot:
        beeps_left = 0
        buzzer.value(1 if (now % 300) < 150 else 0)
    elif beeps_left > 0:
        phase = time.ticks_diff(now, beep_start)
        if phase < 200:
            buzzer.value(1)
        elif phase < 400:
            buzzer.value(0)
        else:
            beeps_left -= 1
            beep_start = now
    else:
        buzzer.value(0)


# ======================= STARTUP =======================
lcd.clear()
if SELF_TEST:
    show("Self test", "Fan on for 2 s")
    buzzer.value(1)
    time.sleep_ms(150)
    buzzer.value(0)
    fan.set(1.0)
    time.sleep(2)
    fan.set(0)
lcd.clear()

hot = gas = fan_heat = False
t_boot = time.ticks_ms()
last_lcd = last_print = 0
prev_alerts = set()

# ======================= MAIN LOOP =======================
while True:
    now = time.ticks_ms()
    uptime_s = time.ticks_diff(now, t_boot) // 1000

    update_temp(now)
    setpoint = read_setpoint()
    gas_v = read_gas_v()

    # ---- flags with hysteresis ----
    if temp is not None:
        if temp > TEMP_ALARM_C:
            hot = True
        elif temp < TEMP_ALARM_CLEAR_C:
            hot = False
        if temp > setpoint + FAN_ON_ABOVE_SET:
            fan_heat = True
        elif temp < setpoint + FAN_OFF_ABOVE_SET:
            fan_heat = False
    else:
        hot = fan_heat = False

    # DO pin: module's own comparator (threshold set by the trimpot on the module)
    do_val = gas_do_pin.value()
    gas_do = (do_val == 0) if GAS_DO_ACTIVE_LOW else (do_val == 1)

    if uptime_s > GAS_WARMUP_S:
        if gas_v >= GAS_ON_V or gas_do:
            gas = True
        elif gas_v <= GAS_OFF_V and not gas_do:
            gas = False
    else:
        gas = False

    # ---- actuators ----
    if temp is None or hot:
        heater.set(0)                                   # fail-safe
    else:
        heater.set((setpoint - temp) / HEAT_BAND_C)     # proportional

    fan.set(1.0 if (fan_heat or hot or gas) else 0.0)

    # ---- alerts + buzzer ----
    alerts = []
    if temp is None: alerts.append("!TEMP SENSOR")
    if hot:          alerts.append("!HOT >{:.0f}C".format(TEMP_ALARM_C))
    if gas:          alerts.append("!GAS")
    cur = set(alerts)
    new_alert = bool(cur - prev_alerts)
    prev_alerts = cur
    update_buzzer(now, hot, new_alert)

    # ---- LCD (every 500 ms) ----
    if time.ticks_diff(now, last_lcd) >= 500:
        last_lcd = now
        t_txt = "{:4.1f}".format(temp) if temp is not None else "--.-"
        line1 = "T:{}C Set:{:4.1f}".format(t_txt, setpoint)
        status = "G:{:.2f}V Fan:{}".format(gas_v, "ON" if fan.frac > 0 else "off")
        pages = [status] + alerts
        line2 = pages[(now // 2000) % len(pages)] if alerts else status
        show(line1, line2)

    # ---- serial log (every 2 s) ----
    if time.ticks_diff(now, last_print) >= 2000:
        last_print = now
        print(
            "TEMP:", temp,
            "| SET:", setpoint,
            "| GAS RAW:", gas_raw,
            "| GAS VOLTAGE:", round(gas_v, 3),
            "| GAS DO:", do_val,
            "| GAS STATUS:", gas,
            "| HEATER:", heater.frac,
            "| FAN:", fan.frac)

    time.sleep_ms(50)