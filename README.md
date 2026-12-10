# Improved_chicken-brooder
ESP32 + MicroPython chick brooder controller: holds a set temperature with proportional heating, ventilates on high heat or poor air quality, and sounds an alarm when unsafe. Adjustable setpoint knob, DS18B20 and gas sensor, live LCD readout.


## Features

- **Adjustable setpoint** from 20.0 to 38.0 °C in 0.5 °C steps, set with a potentiometer.
- **Proportional heater control** (PWM). Full power when 2 °C or more below the setpoint, tapering to zero at the setpoint.
- **Fan control with hysteresis.** Turns on at setpoint + 1.0 °C, off below setpoint + 0.3 °C. Also runs on overheat or a gas alert.
- **Overheat alarm.** Fast continuous beeping above 35.0 °C until the temperature drops below 34.5 °C. The heater is forced off while overheated.
- **Gas monitoring** using both the analog (AO) and digital (DO) outputs of an MQ-style gas sensor module, with a warm-up delay.
- **Fail-safe.** If the temperature sensor is missing or gives no valid reading for 10 seconds, the heater is switched off and an alert is shown.
- **16x2 LCD** showing temperature, setpoint, gas voltage, fan state and active alerts.
- **Serial log** every 2 seconds for debugging and calibration.

## Hardware

| Part | Notes |
|------|-------|
| ESP32 dev board | Running MicroPython |
| DS18B20 temperature sensor | Needs a 4.7 kΩ pull-up between data and 3.3 V |
| 16x2 I2C LCD (LCD1602) | Uses the `lcd1602` MicroPython library |
| MQ-style gas sensor module | Both AO and DO outputs are used |
| 10 kΩ potentiometer | Setpoint dial |
| Heater | Driven through a logic-level MOSFET, not directly from the GPIO |
| Fan | Driven through a MOSFET or transistor, with a flyback diode |
| Buzzer | Active buzzer |

## Pin Map

| Function | GPIO |
|----------|------|
| LCD SCL | 26 |
| LCD SDA | 27 |
| DS18B20 data | 4 |
| Gas sensor AO (analog) | 34 |
| Gas sensor DO (digital) | 25 |
| Setpoint potentiometer | 35 |
| Heater (PWM) | 15 |
| Fan (PWM) | 17 |
| Buzzer | 13 |

Change any of these in the `PINS` section at the top of `main.py`.

## Wiring Cautions

- **Gas sensor voltage.** MQ modules powered from 5 V put up to 5 V on both AO and DO. ESP32 pins are **not** 5 V tolerant. Use a voltage divider on each (for example 10 kΩ and 10 kΩ for a 2:1 ratio on AO). The code assumes a 2:1 divider on AO (`GAS_SCALE = 2.0`). If you use a different ratio, update `GAS_SCALE`. DO also needs a divider (such as 10 kΩ and 20 kΩ) if the module runs on 5 V. If the module runs on 3.3 V, connect directly and set `GAS_SCALE = 1.0`.
- **Heater safety.** This is a heating device near live animals. Add an independent hardware safeguard, such as a thermal fuse or a mechanical thermostat in series with the heater, so a software or sensor failure cannot cause overheating. Use a properly rated supply and wiring for your heater's power draw.
- **Fan and heater loads** should be switched with MOSFETs or transistors rated for the current, never connected straight to a GPIO.

## Installation

1. Flash MicroPython onto the ESP32.
2. Copy these files to the board (with Thonny, `mpremote`, or similar):
   - `main.py` (this controller)
   - `lcd1602.py` (the LCD library your setup uses)
3. Reset the board. `main.py` runs automatically at boot.

Example with `mpremote`:

```
mpremote cp main.py :main.py
mpremote cp lcd1602.py :lcd1602.py
mpremote reset
```

## Startup

With `SELF_TEST = True`, the controller shows "Self test", gives one short beep and runs the fan for 2 seconds so you can confirm the wiring. Set it to `False` to skip this.

## How It Works

### Temperature and heating

The DS18B20 is read without blocking the main loop. The readings of 85.0 °C (the sensor's power-on value) and anything below -50 °C are ignored. If no valid reading arrives for 10 seconds, the temperature is treated as missing.

The heater duty is `(setpoint - temp) / HEAT_BAND_C`, limited to 0–100%. The heater is forced off when the temperature is missing or the overheat alarm is active.

### Fan

The fan runs at full speed when any of these is true:

- Temperature is above the setpoint by `FAN_ON_ABOVE_SET` (stays on until it falls below `FAN_OFF_ABOVE_SET`)
- The overheat alarm is active
- A gas alert is active

### Gas alert

The AO reading is averaged over 20 samples and converted to the sensor's output voltage using `GAS_SCALE`. The gas alert:

- Turns **on** when AO reaches `GAS_ON_V` (1.0 V) **or** the DO pin signals gas
- Turns **off** when AO falls to `GAS_OFF_V` (0.8 V) **and** DO is no longer triggered
- Is ignored during the first `GAS_WARMUP_S` seconds after boot while the sensor warms up

`GAS_DO_ACTIVE_LOW = True` matches most modules, which pull DO low on detection. Set it to `False` if yours is the opposite. The DO threshold is set by the small trimpot on the gas module itself.

### Buzzer

| Situation | Sound |
|-----------|-------|
| Overheating | Fast continuous beeping until the temperature drops below 34.5 °C |
| Any other new alert (gas, sensor lost) | Three short beeps, then silent |

### LCD

- **Line 1:** `T:xx.xC Set:xx.x`
- **Line 2:** `G:x.xxV Fan:ON/off`. When alerts are active, it rotates every 2 seconds between this status and each alert (`!TEMP SENSOR`, `!HOT >35C`, `!GAS`).

## Settings

All tunable values are near the top of `main.py`.

| Setting | Default | Meaning |
|---------|---------|---------|
| `SET_MIN_C`, `SET_MAX_C` | 20.0, 38.0 | Setpoint range |
| `SET_STEP_C` | 0.5 | Setpoint resolution |
| `TEMP_ALARM_C` | 35.0 | Overheat alarm on |
| `TEMP_ALARM_CLEAR_C` | 34.5 | Overheat alarm off |
| `HEAT_BAND_C` | 2.0 | Degrees below setpoint for full heat |
| `FAN_ON_ABOVE_SET` | 1.0 | Fan on this far above setpoint |
| `FAN_OFF_ABOVE_SET` | 0.3 | Fan off this far above setpoint |
| `GAS_SCALE` | 2.0 | Multiplier to undo the AO voltage divider |
| `GAS_ON_V`, `GAS_OFF_V` | 1.0, 0.8 | Gas alert thresholds (sensor volts) |
| `GAS_WARMUP_S` | 60 | Gas warm-up delay in seconds |
| `GAS_DO_ACTIVE_LOW` | True | DO polarity |
| `SELF_TEST` | True | Fan and buzzer test at boot |

## Serial Output

Every 2 seconds the controller prints a line like:

```
TEMP: 33.5 | SET: 34.0 | GAS RAW: 812.4 | GAS VOLTAGE: 0.74 | GAS DO: 1 | GAS STATUS: False | HEATER: 0.25 | FAN: 0.0
```

Use this to calibrate the gas thresholds: note the `GAS VOLTAGE` in clean air after warm-up, then set `GAS_ON_V` and `GAS_OFF_V` comfortably above it.

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| `!TEMP SENSOR` on the LCD | DS18B20 not connected, missing 4.7 kΩ pull-up, or wrong pin |
| Gas voltage stuck near 0 or at maximum | AO wired to the wrong pin, or no divider or wrong `GAS_SCALE` |
| Gas alert right after boot | Sensor still warming up. Use `GAS_WARMUP_S` of 60 or more. Gas module readings also drift for several minutes |
| Gas alert never triggers from DO | Wrong polarity. Toggle `GAS_DO_ACTIVE_LOW`, or adjust the module's trimpot |
| Setpoint jumps around | Noisy potentiometer wiring. Add a 0.1 µF capacitor from the wiper to GND |
| `SyntaxError` at boot | Check indentation, especially in the gas warm-up block |
