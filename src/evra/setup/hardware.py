"""What this PC has, so first-run setup can choose models that run well on it.

Only the standard library: Win32 through ctypes (memory, cores, CPU features, the DXGI graphics
adapters), the registry (CPU name, graphics memory, drivers) and NVIDIA's `nvidia-smi` when it is
installed (exact memory, driver, compute capability). A reading that fails leaves its value
unknown and is logged by its error type only: the probe itself never fails. Nothing is sent
anywhere. Measured on the dev PC in `spikes/hw_probe.py` (DECISIONS, "First-run setup").
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import structlog

log = structlog.get_logger(__name__)

MIB = 1 << 20
Vendor = Literal["nvidia", "amd", "intel", "other"]
VENDOR_IDS: dict[int, Vendor] = {0x10DE: "nvidia", 0x1002: "amd", 0x1022: "amd", 0x8086: "intel"}
MICROSOFT_VENDOR = 0x1414  # the Basic Render Driver, remote display adapters
# Less dedicated memory than this: a GPU that shares the PC's memory (Intel's and AMD's built-in
# graphics report 128-512 MB). Ollama leaves such GPUs out (its log: "dropping integrated GPU").
INTEGRATED_BELOW_MB = 2048
SMI_TIMEOUT_S = 10.0


@dataclass(frozen=True)
class DxgiAdapter:
    name: str
    vendor_id: int
    dedicated_mb: int
    software: bool


@dataclass(frozen=True)
class RegistryAdapter:
    name: str
    vendor_id: int
    memory_mb: int  # HardwareInformation.qwMemorySize; 0 when the driver does not set it
    driver: str


@dataclass(frozen=True)
class SmiGpu:
    name: str
    memory_mb: int
    driver: str
    compute: str


@dataclass(frozen=True)
class Gpu:
    name: str
    vendor: Vendor
    vram_mb: int
    integrated: bool
    driver: str = ""
    compute: str = ""  # NVIDIA's compute capability ("12.0"); "" when unknown


@dataclass(frozen=True)
class Hardware:
    arch: str  # "x64", "arm64", "x86", or "" when unknown: the PC's own, not Python's
    windows_build: int  # 0 when unknown
    cpu: str
    cores: int  # physical; 0 when unknown
    threads: int  # logical
    avx2: bool
    ram_mb: int  # 0 when unknown
    gpus: tuple[Gpu, ...] = ()

    def best_gpu(self) -> Gpu | None:
        """The discrete GPU with the most memory: the one a model would run on, if any."""
        usable = [g for g in self.gpus if not g.integrated and g.vendor != "other"]
        return max(usable, key=lambda g: g.vram_mb, default=None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Readers:
    """Where each value comes from: Windows' own calls, or fakes in tests."""

    arch: Callable[[], str]
    windows_build: Callable[[], int]
    cpu: Callable[[], str]
    cores: Callable[[], int]
    threads: Callable[[], int]
    avx2: Callable[[], bool]
    ram_mb: Callable[[], int]
    dxgi: Callable[[], Sequence[DxgiAdapter]]
    registry: Callable[[], Sequence[RegistryAdapter]]
    nvidia: Callable[[], Sequence[SmiGpu]]


def probe(readers: Readers | None = None) -> Hardware:
    """Read this PC. Takes about a quarter of a second, most of it `nvidia-smi`."""
    r = readers or windows_readers()
    hardware = Hardware(
        arch=_read("arch", r.arch, ""),
        windows_build=_read("windows_build", r.windows_build, 0),
        cpu=_read("cpu", r.cpu, ""),
        cores=_read("cores", r.cores, 0),
        threads=_read("threads", r.threads, 0),
        avx2=_read("avx2", r.avx2, False),
        ram_mb=_read("ram", r.ram_mb, 0),
        gpus=merge_gpus(
            _read("dxgi", r.dxgi, ()), _read("registry", r.registry, ()), _read("smi", r.nvidia, ())
        ),
    )
    log.info(
        "hardware_probed",
        arch=hardware.arch,
        build=hardware.windows_build,
        cores=hardware.cores,
        threads=hardware.threads,
        avx2=hardware.avx2,
        ram_mb=hardware.ram_mb,
        gpus=[
            f"{g.vendor}:{g.vram_mb}{':integrated' if g.integrated else ''}" for g in hardware.gpus
        ],
    )
    return hardware


def _read[T](what: str, reader: Callable[[], T], unknown: T) -> T:
    try:
        return reader()
    except Exception as exc:  # one reading never stops the rest
        log.warning("hardware_unread", what=what, error=type(exc).__name__)
        return unknown


def _key(name: str) -> str:
    return " ".join(name.lower().split())


def merge_gpus(
    dxgi: Sequence[DxgiAdapter], registry: Sequence[RegistryAdapter], smi: Sequence[SmiGpu]
) -> tuple[Gpu, ...]:
    """One entry per graphics adapter. DXGI lists them; the registry's 64-bit memory size is
    exact where DXGI leaves out what the driver keeps (11,944 MB against 12,227 MB on the dev PC);
    nvidia-smi, where present, is exact for NVIDIA and adds the driver and compute capability.
    Without DXGI the registry's display adapters stand in."""
    adapters = [a for a in dxgi if not a.software and a.vendor_id != MICROSOFT_VENDOR]
    if not adapters:
        adapters = [
            DxgiAdapter(r.name, r.vendor_id, r.memory_mb, software=False)
            for r in registry
            if r.vendor_id != MICROSOFT_VENDOR
        ]
    reg_left = list(registry)
    smi_left = list(smi)
    gpus: list[Gpu] = []
    for adapter in adapters:
        vendor = VENDOR_IDS.get(adapter.vendor_id, "other")
        vram, driver, compute = adapter.dedicated_mb, "", ""
        reg = _take(
            reg_left, (adapter.vendor_id, _key(adapter.name)), lambda r: (r.vendor_id, _key(r.name))
        )
        if reg is not None:
            vram = max(vram, reg.memory_mb)
            driver = reg.driver
        if vendor == "nvidia":
            nv = _take(smi_left, _key(adapter.name), lambda s: _key(s.name))
            if nv is not None:
                vram = nv.memory_mb or vram
                driver = nv.driver or driver
                compute = nv.compute
        gpus.append(
            Gpu(
                name=adapter.name.strip(),
                vendor=vendor,
                vram_mb=vram,
                integrated=vram < INTEGRATED_BELOW_MB,
                driver=driver,
                compute=compute,
            )
        )
    return tuple(gpus)


def _take[T, K](items: list[T], wanted: K, key: Callable[[T], K]) -> T | None:
    """The first item whose key is `wanted`, taken out so a second identical card gets the next."""
    for index, item in enumerate(items):
        if key(item) == wanted:
            return items.pop(index)
    return None


def free_mb(path: Path) -> int:
    """Free space, in decimal megabytes (as downloads are counted), on the drive that holds
    `path` (or would: the nearest folder that exists)."""
    existing = path
    while not existing.exists() and existing.parent != existing:
        existing = existing.parent
    return shutil.disk_usage(existing).free // 1_000_000


# --- Windows -------------------------------------------------------------------------------


def windows_readers() -> Readers:
    """The real readers. Off Windows each one fails, so every value is unknown."""
    return Readers(
        arch=_native_arch,
        windows_build=lambda: sys.getwindowsversion().build,
        cpu=_cpu_name,
        cores=_physical_cores,
        threads=lambda: os.cpu_count() or 0,
        avx2=_avx2,
        ram_mb=_ram_mb,
        dxgi=_dxgi_adapters,
        registry=_registry_adapters,
        nvidia=_nvidia_smi,
    )


def _windows() -> None:
    if sys.platform != "win32":
        raise OSError("not Windows")


_MACHINES = {0x8664: "x64", 0xAA64: "arm64", 0x014C: "x86"}


def _native_arch() -> str:
    """The PC's own architecture, not this Python's: an x64 Python on an ARM64 PC (emulated)
    reports AMD64 to `platform.machine()`, but IsWow64Process2 tells the native machine."""
    _windows()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    process_machine, native_machine = wintypes.USHORT(), wintypes.USHORT()
    is_wow64_process2 = getattr(kernel32, "IsWow64Process2", None)
    if is_wow64_process2 is None:  # before Windows 10 1709
        machine = platform.machine().lower()
        return {"amd64": "x64", "arm64": "arm64", "x86": "x86"}.get(machine, machine)
    # the pseudo-handle is (HANDLE)-1: typed, so it is not cut to a 32-bit int
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    is_wow64_process2.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.USHORT),
        ctypes.POINTER(wintypes.USHORT),
    ]
    is_wow64_process2.restype = wintypes.BOOL
    if not is_wow64_process2(
        kernel32.GetCurrentProcess(), ctypes.byref(process_machine), ctypes.byref(native_machine)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return _MACHINES.get(native_machine.value, f"{native_machine.value:#06x}")


_CPU_KEY = "\\".join(["HARDWARE", "DESCRIPTION", "System", "CentralProcessor", "0"])


def _cpu_name() -> str:
    _windows()
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _CPU_KEY) as key:
        return " ".join(str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).split())


def _physical_cores() -> int:
    """One RelationProcessorCore record per physical core (P and E cores alike)."""
    _windows()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    relation_processor_core = 0
    size = wintypes.DWORD(0)
    kernel32.GetLogicalProcessorInformationEx(relation_processor_core, None, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    if not kernel32.GetLogicalProcessorInformationEx(
        relation_processor_core, buffer, ctypes.byref(size)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    cores, offset = 0, 0
    while offset < size.value:
        # SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX starts with Relationship and Size (DWORDs)
        relationship, record_size = (wintypes.DWORD * 2).from_buffer(buffer, offset)
        if record_size == 0:
            break
        cores += relationship == relation_processor_core
        offset += record_size
    return cores


def _avx2() -> bool:
    _windows()
    import ctypes

    pf_avx2_instructions_available = 40
    return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(pf_avx2_instructions_available))


def _ram_mb() -> int:
    _windows()
    import ctypes
    from ctypes import wintypes

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(status.ullTotalPhys) // MIB


def _dxgi_adapters() -> list[DxgiAdapter]:
    """IDXGIFactory1::EnumAdapters1 and IDXGIAdapter1::GetDesc1, called through their vtables
    (slots 12 and 10; slot 2 is IUnknown::Release)."""
    _windows()
    import ctypes
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class Luid(ctypes.Structure):
        _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

    class AdapterDesc1(ctypes.Structure):
        _fields_ = [
            ("Description", ctypes.c_wchar * 128),
            ("VendorId", ctypes.c_uint),
            ("DeviceId", ctypes.c_uint),
            ("SubSysId", ctypes.c_uint),
            ("Revision", ctypes.c_uint),
            ("DedicatedVideoMemory", ctypes.c_size_t),
            ("DedicatedSystemMemory", ctypes.c_size_t),
            ("SharedSystemMemory", ctypes.c_size_t),
            ("AdapterLuid", Luid),
            ("Flags", ctypes.c_uint),
        ]

    def method(obj: ctypes.c_void_p, slot: int, *argtypes: Any) -> Any:
        vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[slot])

    iid_factory1 = Guid(
        0x770AAE78,
        0xF26F,
        0x4DBA,
        (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87),
    )
    not_found = 0x887A0002  # DXGI_ERROR_NOT_FOUND: past the last adapter
    software_flag = 2  # DXGI_ADAPTER_FLAG_SOFTWARE
    factory = ctypes.c_void_p()
    result = ctypes.WinDLL("dxgi").CreateDXGIFactory1(
        ctypes.byref(iid_factory1), ctypes.byref(factory)
    )
    if result != 0:
        raise OSError(f"CreateDXGIFactory1 failed: {result & 0xFFFFFFFF:#010x}")
    adapters: list[DxgiAdapter] = []
    try:
        for index in range(64):
            adapter = ctypes.c_void_p()
            result = method(factory, 12, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p))(
                factory, index, ctypes.byref(adapter)
            )
            if result & 0xFFFFFFFF == not_found:
                break
            if result != 0:
                raise OSError(f"EnumAdapters1 failed: {result & 0xFFFFFFFF:#010x}")
            try:
                desc = AdapterDesc1()
                if (
                    method(adapter, 10, ctypes.POINTER(AdapterDesc1))(adapter, ctypes.byref(desc))
                    == 0
                ):
                    adapters.append(
                        DxgiAdapter(
                            name=str(desc.Description),
                            vendor_id=int(desc.VendorId),
                            dedicated_mb=int(desc.DedicatedVideoMemory) // MIB,
                            software=bool(desc.Flags & software_flag),
                        )
                    )
            finally:
                method(adapter, 2)(adapter)
    finally:
        method(factory, 2)(factory)
    return adapters


_DISPLAY_CLASS = "\\".join(
    ["SYSTEM", "CurrentControlSet", "Control", "Class", "{4d36e968-e325-11ce-bfc1-08002be10318}"]
)
_VENDOR_IN_ID = re.compile(r"VEN_([0-9A-F]{4})", re.IGNORECASE)


def _registry_adapters() -> list[RegistryAdapter]:
    """The display class's numbered keys: one per installed display driver."""
    _windows()
    import winreg

    def value(key: winreg.HKEYType, name: str) -> object:
        try:
            return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None

    adapters: list[RegistryAdapter] = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS) as display_class:
        for index in range(256):
            try:
                sub = winreg.EnumKey(display_class, index)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(display_class, sub) as key:
                    name = value(key, "DriverDesc")
                    device = value(key, "MatchingDeviceId")
                    memory = value(key, "HardwareInformation.qwMemorySize")
                    driver = value(key, "DriverVersion")
            except OSError:  # a key this user may not read
                continue
            vendor = _VENDOR_IN_ID.search(device) if isinstance(device, str) else None
            if not isinstance(name, str) or vendor is None:
                continue
            adapters.append(
                RegistryAdapter(
                    name=name,
                    vendor_id=int(vendor.group(1), 16),
                    memory_mb=memory // MIB if isinstance(memory, int) else 0,
                    driver=driver if isinstance(driver, str) else "",
                )
            )
    return adapters


def _nvidia_smi() -> list[SmiGpu]:
    """NVIDIA's own tool, installed with its driver. No NVIDIA driver: no GPUs from here."""
    _windows()
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return []
    rows = _smi_rows(exe, "name,memory.total,driver_version,compute_cap")
    if rows is None:  # drivers before 510 have no compute_cap field
        rows = [[*row, ""] for row in _smi_rows(exe, "name,memory.total,driver_version") or []]
    gpus: list[SmiGpu] = []
    for row in rows:
        if len(row) < 4:
            continue
        name, memory, driver, compute = row[:4]
        gpus.append(
            SmiGpu(
                name, int(memory) if memory.isdigit() else 0, driver, compute.replace("[N/A]", "")
            )
        )
    return gpus


def _smi_rows(exe: str, fields: str) -> list[list[str]] | None:
    run = subprocess.run(
        [exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        timeout=SMI_TIMEOUT_S,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if run.returncode != 0:
        return None
    return [
        [part.strip() for part in line.split(",")]
        for line in run.stdout.splitlines()
        if line.strip()
    ]
