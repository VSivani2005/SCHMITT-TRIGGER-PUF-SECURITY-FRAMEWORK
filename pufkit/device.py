"""Serial driver, identical protocol on both platforms (docs/PROTOCOL.md).
FPGA: Basys 3 USB-UART at 115200. MCU: Pico USB-CDC (baud ignored)."""
import struct
import time

ERR = 0xFFFFFF


class LinkError(RuntimeError):
    pass


class PufDevice:
    def __init__(self, port, baud=115200, timeout=2.0):
        try:
            import serial
        except ImportError as e:
            raise RuntimeError("pyserial missing: pip install pyserial") from e
        self.ser = serial.Serial(port, baudrate=baud, timeout=timeout)
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.n_pins, self.fw = self.ping()
        self.platform = "mcu" if self.fw & 0x80 else "fpga"
        self.tick_ps = self._info()

    # ------------------------------------------------------------- plumbing
    def close(self):
        self.ser.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _xfer(self, payload, n):
        self.ser.write(bytes(payload))
        d = self.ser.read(n)
        if len(d) != n:
            self.ser.reset_input_buffer()
            raise LinkError(f"expected {n} bytes, got {len(d)}")
        return d

    @staticmethod
    def _u24(b):
        v = struct.unpack(">I", b"\x00" + bytes(b))[0]
        return None if v == ERR else v

    def _info(self):
        if (self.fw & 0x7F) < 3:              # v2 FPGA bitstream has no INFO
            return 10000
        return struct.unpack(">I", self._xfer([0x02], 4))[0]

    # ------------------------------------------------------------- commands
    def ping(self):
        r = self._xfer([0x01], 3)
        if r[0] != 0xA5:
            raise LinkError(f"bad ping reply {r.hex()}")
        return r[1], r[2]

    def measure(self, pin):
        return self._u24(self._xfer([0x0A, pin], 3))

    def measure_hl(self, pin):
        r = self._xfer([0x0C, pin], 6)
        return self._u24(r[:3]), self._u24(r[3:])

    def sweep(self):
        r = self._xfer([0x0B], 3 * self.n_pins)
        return [self._u24(r[3 * i:3 * i + 3]) for i in range(self.n_pins)]

    def sweep_hl(self):
        """-> (t_high list, period list) in ticks."""
        r = self._xfer([0x0E], 6 * self.n_pins)
        th = [self._u24(r[6 * i:6 * i + 3]) for i in range(self.n_pins)]
        p = [self._u24(r[6 * i + 3:6 * i + 6]) for i in range(self.n_pins)]
        return th, p

    def conntest(self):
        return struct.unpack(">II", self._xfer([0x0D], 8))

    def temp_c(self, vdd=3.3):
        raw = struct.unpack(">H", self._xfer([0x11], 2))[0]
        if self.platform == "fpga":                       # XADC, UG480
            return raw * 503.975 / 4096 - 273.15
        v = raw * vdd / 4096                              # RP2040 datasheet 4.9.5
        return 27.0 - (v - 0.706) / 0.001721

    def set_schmitt(self, enable):
        if self.platform != "mcu":
            raise LinkError("Schmitt enable/disable exists only on the MCU")
        self._xfer([0x10, 1 if enable else 0], 1)

    def load_helper(self, blob):
        if self.platform != "mcu":
            raise LinkError("on-device key generation exists only on the MCU")
        if len(blob) > 255:
            raise ValueError("helper too long")
        r = self._xfer([0x20, len(blob)] + list(blob), 1)
        if r[0] != 0x20:
            raise LinkError("helper rejected")

    def keygen(self, avg=64):
        """On-device reconstruction. -> (status, fingerprint bytes, n_err, elapsed_us)
        status 0 ok, 1 ECC failure, 2 tag mismatch, 3 bad helper, 4 measurement timeout."""
        self.ser.timeout = max(self.ser.timeout, 5.0)
        r = self._xfer([0x21, avg & 0xFF, avg >> 8], 14)
        return r[0], bytes(r[1:9]), r[9], struct.unpack(">I", r[10:14])[0]

    def last_compute_us(self):
        """Time of the last on-device reconstruction without the measurement."""
        return struct.unpack(">I", self._xfer([0x22], 4))[0]
