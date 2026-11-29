# Tutorial: Calibrating an ECU and keeping its data sets

| | |
|---|---|
| **You will learn** | the Calibration window against a virtual ECU made from a model's C code: measuring with DAQ, changing values within their limits, the reference page, recording; saving the calibration as a DCM data set, comparing and loading one; flash images (Intel HEX, S-records) |
| **Before this** | [From model to ECU C code](model-to-code.md), [Live calibration over XCP](xcp-calibration.md); read [Measurement and calibration](../calibration.md) first |
| **Level and time** | intermediate, about 35 minutes |
| **Follow along** | start the editor (`uv run nervus`), **File ▸ Open** `examples/throttle_ecu.nervus`, press **▶** and double-click the scopes; the figures below come from the same model |
| **Topic** | ECU software, communication and diagnostics ▸ Vehicle networks ([all tutorials](index.md)) |

Calibration engineers tune an ECU while it runs: they watch its variables, change its parameters, and keep the
result as a **data set** they can compare, share and load again. This tutorial does that with the throttle
controller of [From model to ECU C code](model-to-code.md), running as a **virtual ECU**: its generated C code,
compiled and running in real time on your computer, reachable over XCP exactly like a real ECU on a bench.

!!! warning "On a bench, not on the road"
    The same windows work against real ECUs. Change a real vehicle's calibration only on a test bench or a test
    vehicle, never on a car in traffic.

## 1. Connect to the virtual ECU

Open `examples/throttle_ecu.nervus` and choose **Tools ▸ Calibration…**. As target choose **Virtual ECU of this
model** and the subsystem **ECU**, then press **Connect**. Nervus generates the code, compiles it (a C compiler is
needed, as for software-in-the-loop tests), writes the A2L file with the addresses of the variables, and starts
the ECU and its XCP slave. The left side lists what the A2L file describes: 5 **measurements** and 7
**characteristics** (the controller's gains and limits).

![The Calibration window, measuring the virtual ECU](../images/calibration.png)

## 2. Measure

Tick `ECU_B.target_deg`, `ECU_B.tps_deg` and `ECU_B.throttle_pi`. The status line says *Measuring with DAQ*: the
ECU sends the values by itself at every cycle of its 10 ms task, with its own time stamps, as production ECUs do.
The plot shows the throttle following the target.

## 3. Calibrate within limits

Click `ECU_P.Kp`, the proportional gain. Its value (1.5) is read from the ECU and shown in the editor with its
allowed range from the A2L file. Type `2` and press Enter: Nervus converts it to the ECU's raw value, writes only
the bytes that change, reads it back, and lists the change in the **write log** (`ECU_P.Kp: 1.5 → 2`). The
throttle now reacts faster. Try `1e13`: refused, outside the limits of the A2L file.

**Reference page**: switch to it and `Kp` is 1.5 again; the ECU runs its original, safe calibration. Switch back
to the **working page** and your change is there again. This is how a calibration engineer gets back to a known
state in one click.

## 4. Keep the calibration as a data set

Press **Save data set…** and save `throttle.dcm`. It is a **DCM** file, the format INCA and CANape exchange
calibrations in, readable as text:

```text
FESTWERT ECU_P.Kp
   LANGNAME "Proportional gain"
   EINHEIT_W "%/°"
   WERT 2.0
END
```

Edit it in a text editor: set `ECU_P.Ki` to a new value and save. Then press **Load data set…** and choose it:
Nervus compares the file with the ECU, lists what differs (`ECU_P.Ki: 1 values differ, by up to …`), and asks
before it writes. Every value is checked against the A2L limits, and every write goes into the write log.

**● Record** records the ticked measurements; the recording opens in the [Data Inspector](../data-inspector.md),
next to simulations, to compare the behaviour before and after the change.

## 5. Data sets without an ECU: flash images

An ECU's calibration is also in its **flash image**, the file the compiler writes and the flashing tool loads:
Intel HEX (`.hex`) or Motorola S-records (`.s19`). With the A2L file, Nervus reads the calibration from an image
by name and writes a data set back into it. `examples/data_sets.py` does it for a small engine ECU
(`examples/data/ecu_calibration.a2l`: an idle speed, a gear default, a fan curve and an ignition map):

```bash
uv run python examples/data_sets.py
```

```text
VALUE  idle_rpm       800.0 rpm
VALUE  gear_default   D
CURVE  fan_duty       [0.0, 30.0, 70.0, 100.0] %
MAP    spark_advance  [[30.0, 22.0, 14.0], [34.0, 28.0, 18.0], [38.0, 32.0, 22.0], [40.0, 34.0, 24.0]] deg
tuned vs factory:
   fan_duty: 3 values differ, by up to 10
   idle_rpm: 1 values differ, by up to 50
   spark_advance: 1 values differ, by up to 1
written into ecu_tuned.s19: fan_duty, idle_rpm, spark_advance
```

The same from the command line:

```bash
uv run python -m nervus.datasets info examples/data/ecu_calibration.hex
uv run python -m nervus.datasets read examples/data/ecu_calibration.hex --a2l examples/data/ecu_calibration.a2l --out factory.dcm
uv run python -m nervus.datasets compare factory.dcm examples/data/ecu_calibration.dcm
uv run python -m nervus.datasets write examples/data/ecu_calibration.hex tuned.dcm --a2l examples/data/ecu_calibration.a2l --out tuned.s19
```

See [Data sets](../calibration.md#data-sets) for every command and the Python functions.

## Experiments

1. **Limits**: in a copy of `ecu_calibration.dcm`, set `idle_rpm` to 2000 and write it into the image with
   `python -m nervus.datasets write`: it is reported as *outside the A2L limits, not written* (600 to 1200 rpm).
2. **Merge**: take only the fan curve from a tuned data set into the factory one:
   `python -m nervus.datasets merge factory.dcm tuned.dcm --names fan_duty --out merged.dcm`.
3. **Seed and key**: write a file `key.py` with `def key(seed): return bytes(b ^ 0x5A for b in seed)`, choose it
   with **Seed & key…**, and connect again; the virtual ECU then protects calibration as a production ECU does
   (see [Measurement and calibration](../calibration.md#connect)).
4. **Flash it**: open **Tools ▸ Diagnostics (UDS)…**, choose the simulated ECU, **Connect**, and on the
   **Flash** tab program `examples/data/ecu_tuned.s19`: the tuned calibration goes into the ECU's flash through
   its bootloader, as on a bench ([Flashing](../uds.md#flashing)).

## Next

Next in this topic: [On-board diagnostics and trouble codes](obd-diagnostics.md). Or pick another one from the [tutorial overview](index.md).
