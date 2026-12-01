"""Native Windows HID driver for Gigabyte IT5702/IT8297 (exposes BOTH D_LED1 and D_LED2)."""
from __future__ import annotations

import ctypes
import struct
import threading
import time
from ctypes import wintypes
from typing import List, Optional, Tuple

RGB = Tuple[int, int, int]

VID_ITE = 0x048D
PID_IT5702 = 0x5702
USAGE_PAGE_FUSION = 0xFF89
USAGE_FUSION = 0x00CC

REPORT_ID = 0xCC
BUF_SIZE = 64

HDR_D_LED1_ARGB = 0x58
HDR_D_LED2_ARGB = 0x59

# Windows API constants
DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_hid = ctypes.WinDLL("hid", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
_hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
_hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
_hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
_hid.HidP_GetCaps.restype = wintypes.LONG
_hid.HidD_SetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
_hid.HidD_SetFeature.restype = wintypes.BOOLEAN
_hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
_hid.HidD_GetFeature.restype = wintypes.BOOLEAN

_setupapi.SetupDiGetClassDevsW.argtypes = [
    ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD
]
_setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
]
_setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOLEAN
_setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
]
_setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOLEAN
_setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _find_it5702_path() -> Optional[str]:
    hid_guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    dev_info = _setupapi.SetupDiGetClassDevsW(
        ctypes.byref(hid_guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    )
    if dev_info == INVALID_HANDLE_VALUE:
        return None
    try:
        idx = 0
        if_data = SP_DEVICE_INTERFACE_DATA()
        if_data.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
        while _setupapi.SetupDiEnumDeviceInterfaces(
            dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)
        ):
            idx += 1
            req_size = wintypes.DWORD(0)
            _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req_size), None
            )
            if req_size.value == 0:
                continue
            buf = ctypes.create_string_buffer(req_size.value)
            # cbSize for SP_DEVICE_INTERFACE_DETAIL_DATA_W is 8 on 64-bit, 6 on 32-bit
            cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            struct.pack_into("<I", buf, 0, cb)
            if not _setupapi.SetupDiGetDeviceInterfaceDetailW(
                dev_info, ctypes.byref(if_data), buf, req_size.value, None, None
            ):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            handle = _kernel32.CreateFileW(
                path,
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle == INVALID_HANDLE_VALUE:
                continue
            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if not _hid.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                    continue
                if attrs.VendorID != VID_ITE or attrs.ProductID != PID_IT5702:
                    continue
                ppd = ctypes.c_void_p()
                if not _hid.HidD_GetPreparsedData(handle, ctypes.byref(ppd)):
                    continue
                try:
                    caps = HIDP_CAPS()
                    _hid.HidP_GetCaps(ppd, ctypes.byref(caps))
                    if caps.UsagePage == USAGE_PAGE_FUSION and caps.Usage == USAGE_FUSION:
                        return path
                finally:
                    _hid.HidD_FreePreparsedData(ppd)
            finally:
                _kernel32.CloseHandle(handle)
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(dev_info)
    return None


def _count_to_enum(n: int) -> int:
    if n <= 32:
        return 0  # LEDS_32
    if n <= 64:
        return 1  # LEDS_64
    return 2      # LEDS_256


def _decode_byteorder(cal_u32: int) -> Tuple[int, int, int]:
    """Decode Gigabyte calibration uint32 (e.g. 0x00010002 -> GRB) into (r_idx, g_idx, b_idx)."""
    r_idx = (cal_u32 >> 16) & 0xFF
    g_idx = (cal_u32 >> 8) & 0xFF
    b_idx = cal_u32 & 0xFF
    if sorted((r_idx, g_idx, b_idx)) == [0, 1, 2]:
        return (r_idx, g_idx, b_idx)
    # Standard WS2812B ARGB default on Gigabyte boards is GRB (R=1, G=0, B=2)
    return (1, 0, 2)


class GigabyteIT5702:
    """Direct HID controller for Gigabyte B650M GAMING X AX (D_LED1 + D_LED2)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handle: Optional[int] = None
        self.path: Optional[str] = None
        self.product_str: str = ""
        self.chip_id: int = 0
        self.bo_dled1: Tuple[int, int, int] = (1, 0, 2)
        self.bo_dled2: Tuple[int, int, int] = (1, 0, 2)
        self._led_counts: Tuple[int, int] = (0, 0)
        self._direct_initialized: bool = False

    @property
    def connected(self) -> bool:
        return self._handle is not None

    def connect(self) -> bool:
        with self._lock:
            self.disconnect()
            path = _find_it5702_path()
            if not path:
                return False
            handle = _kernel32.CreateFileW(
                path,
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle == INVALID_HANDLE_VALUE:
                return False
            self._handle = handle
            self.path = path
            self._direct_initialized = False
            self._read_hw_info()
            return True

    def disconnect(self) -> None:
        with self._lock:
            if self._handle is not None:
                try:
                    _kernel32.CloseHandle(self._handle)
                except Exception:
                    pass
                self._handle = None

    def _send_feature(self, data: bytes) -> bool:
        if self._handle is None:
            return False
        buf = ctypes.create_string_buffer(BUF_SIZE)
        n = min(BUF_SIZE, len(data))
        buf[:n] = data[:n]
        return bool(_hid.HidD_SetFeature(self._handle, buf, BUF_SIZE))

    def _get_feature(self) -> Optional[bytes]:
        if self._handle is None:
            return None
        buf = ctypes.create_string_buffer(BUF_SIZE)
        buf[0] = bytes([REPORT_ID])
        if not _hid.HidD_GetFeature(self._handle, buf, BUF_SIZE):
            return None
        return buf.raw

    def _send_cc(self, a: int, b: int = 0, c: int = 0) -> bool:
        pkt = bytearray(BUF_SIZE)
        pkt[0] = REPORT_ID
        pkt[1] = a & 0xFF
        pkt[2] = b & 0xFF
        pkt[3] = c & 0xFF
        return self._send_feature(bytes(pkt))

    def _read_hw_info(self) -> None:
        self._send_cc(0x60, 0x00)
        raw = self._get_feature()
        if not raw or len(raw) < 60:
            return
        # IT8297Report layout:
        # 0..11: header/fw/counts, 12..39: str_product[28], 40: cal_spare0,
        # 44: cal_strip0, 48: cal_strip1, 52: rgb_cali, 56: chip_id
        self.product_str = raw[12:40].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        cal0, cal1, _rgb_cal, chip_id = struct.unpack_from("<IIII", raw, 44)
        self.chip_id = chip_id
        self.bo_dled1 = _decode_byteorder(cal0)
        self.bo_dled2 = _decode_byteorder(cal1)

    def configure_strips(self, dled1_count: int, dled2_count: int) -> None:
        with self._lock:
            if not self.connected:
                return
            c0 = _count_to_enum(dled1_count)
            c1 = _count_to_enum(dled2_count)
            if (c0, c1) != self._led_counts or not self._direct_initialized:
                self._send_cc(0x31, 0x00)  # Disable beat
                # Set LED count buckets for D_LED1 (low nibble) and D_LED2 (high nibble)
                pkt = bytearray(BUF_SIZE)
                pkt[0] = REPORT_ID
                pkt[1] = 0x34
                pkt[2] = (c1 << 4) | c0
                self._send_feature(bytes(pkt))
                # Disable built-in effects on BOTH D_LED1 (0x01) and D_LED2 (0x02) -> enable Direct ARGB!
                self._send_cc(0x32, 0x03)
                time.sleep(0.05)
                self._led_counts = (c0, c1)
                self._direct_initialized = True

    def set_strip(self, strip_idx: int, colors: List[RGB]) -> bool:
        """Send direct RGB colors to strip_idx=0 (D_LED1) or strip_idx=1 (D_LED2)."""
        with self._lock:
            if not self.connected or not colors:
                return False
            hdr = HDR_D_LED1_ARGB if strip_idx == 0 else HDR_D_LED2_ARGB
            bo_r, bo_g, bo_b = self.bo_dled1 if strip_idx == 0 else self.bo_dled2

            total = len(colors)
            sent_bytes = 0
            k = 0
            while k < total:
                chunk = min(19, total - k)
                pkt = bytearray(BUF_SIZE)
                pkt[0] = REPORT_ID
                pkt[1] = hdr
                struct.pack_into("<HB", pkt, 2, sent_bytes, chunk * 3)
                for i in range(chunk):
                    r, g, b = colors[k]
                    off = 5 + i * 3
                    pkt[off + bo_r] = r & 0xFF
                    pkt[off + bo_g] = g & 0xFF
                    pkt[off + bo_b] = b & 0xFF
                    k += 1
                sent_bytes += chunk * 3
                if not self._send_feature(bytes(pkt)):
                    return False
            return True


if __name__ == "__main__":
    dev = GigabyteIT5702()
    ok = dev.connect()
    print("Connected:", ok)
    if ok:
        print("Path:", dev.path)
        print("Product:", dev.product_str)
        print("Chip ID:", hex(dev.chip_id))
        print("D_LED1 byteorder (R,G,B):", dev.bo_dled1)
        print("D_LED2 byteorder (R,G,B):", dev.bo_dled2)
        dev.disconnect()
