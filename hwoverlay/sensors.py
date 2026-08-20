"""Leitura dos sensores de hardware (Windows).

Fontes, em ordem de preferencia por metrica:
  CPU / RAM / rede   -> psutil
  Disco (% ocupado)  -> PDH (\\PhysicalDisk(_Total)\\% Disk Time), fallback psutil
  GPU / VRAM / watts -> nvidia-smi em modo loop, fallback WMI LibreHardwareMonitor
  Temperaturas       -> WMI LibreHardwareMonitor / OpenHardwareMonitor / MSAcpi
  FPS                -> memoria compartilhada do RivaTuner (RTSS), se instalado
"""

from __future__ import annotations

import ctypes
import mmap
import os
import shutil
import struct
import subprocess
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Optional

import psutil

CREATE_NO_WINDOW = 0x08000000
GIB = 1024 ** 3


@dataclass
class MetricSpec:
    key: str
    name: str
    label: str
    unit: str
    scale: float          # valor que representa 100% na barrinha
    dec: int              # casas decimais
    dynamic_scale: bool = False


METRICS: list[MetricSpec] = [
    MetricSpec("cpu", "Processador", "CPU", "%", 100, 0),
    MetricSpec("cput", "Temp. da CPU", "CPU T", "\u00b0C", 100, 0),
    MetricSpec("gpu", "Placa de video", "GPU", "%", 100, 0),
    MetricSpec("gput", "Temp. da GPU", "GPU T", "\u00b0C", 100, 0),
    MetricSpec("vram", "Memoria de video", "VRAM", "GB", 16, 1, dynamic_scale=True),
    MetricSpec("ram", "Memoria RAM", "RAM", "GB", 32, 1, dynamic_scale=True),
    MetricSpec("fps", "Quadros por s.", "FPS", "", 240, 0),
    MetricSpec("disk", "Disco", "DISCO", "%", 100, 0),
    MetricSpec("net", "Rede", "REDE", "Mb", 1000, 0),
    MetricSpec("pwr", "Consumo", "WATTS", "W", 450, 0),
]

METRIC_BY_KEY = {m.key: m for m in METRICS}


# --------------------------------------------------------------------- PDH
class _PdhCounter:
    """Contador de performance do Windows (usado para % de uso do disco)."""

    PDH_FMT_DOUBLE = 0x00000200

    class _Value(ctypes.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

    def __init__(self, path: str) -> None:
        self.ok = False
        self._query = wintypes.HANDLE()
        self._counter = wintypes.HANDLE()
        try:
            self._pdh = ctypes.WinDLL("pdh")
        except OSError:
            return
        if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
            return
        if self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(self._counter)) != 0:
            return
        self._pdh.PdhCollectQueryData(self._query)
        self.ok = True

    def read(self) -> Optional[float]:
        if not self.ok:
            return None
        if self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        value = self._Value()
        if self._pdh.PdhGetFormattedCounterValue(
            self._counter, self.PDH_FMT_DOUBLE, None, ctypes.byref(value)
        ) != 0:
            return None
        return max(0.0, min(100.0, value.doubleValue))


# -------------------------------------------------------------- nvidia-smi
class _NvidiaReader(threading.Thread):
    """Mantem um nvidia-smi em modo loop e le a saida linha a linha."""

    QUERY = "utilization.gpu,temperature.gpu,memory.used,memory.total,power.draw"

    def __init__(self, interval_s: int = 1) -> None:
        super().__init__(daemon=True, name="nvidia-smi")
        self.interval_s = max(1, int(interval_s))
        self.data: dict[str, Optional[float]] = {}
        self.available = False
        self._stop = threading.Event()
        self._proc: Optional[subprocess.Popen] = None

    @staticmethod
    def _exe() -> Optional[str]:
        found = shutil.which("nvidia-smi")
        if found:
            return found
        guess = os.path.join(
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe",
        )
        return guess if os.path.exists(guess) else None

    def run(self) -> None:
        exe = self._exe()
        if not exe:
            return
        while not self._stop.is_set():
            try:
                self._proc = subprocess.Popen(
                    [exe, f"--query-gpu={self.QUERY}", "--format=csv,noheader,nounits",
                     "-l", str(self.interval_s)],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW, text=True, bufsize=1,
                )
            except OSError:
                return
            for line in self._proc.stdout:  # type: ignore[union-attr]
                if self._stop.is_set():
                    break
                self._parse(line)
            if self._stop.is_set():
                break
            time.sleep(3)  # o processo morreu: espera e tenta de novo

    def _parse(self, line: str) -> None:
        parts = [p.strip() for p in line.strip().split(",")]
        if len(parts) < 5:
            return

        def num(text: str) -> Optional[float]:
            try:
                return float(text)
            except ValueError:
                return None

        used, total = num(parts[2]), num(parts[3])
        self.data = {
            "gpu": num(parts[0]),
            "gput": num(parts[1]),
            "vram": None if used is None else used / 1024.0,
            "vram_total": None if total is None else total / 1024.0,
            "pwr": num(parts[4]),
        }
        self.available = True

    def stop(self) -> None:
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.kill()
            except OSError:
                pass


# --------------------------------------------------------------------- WMI
class _WmiReader(threading.Thread):
    """Le temperaturas via LibreHardwareMonitor / OpenHardwareMonitor / ACPI."""

    NAMESPACES = ("LibreHardwareMonitor", "OpenHardwareMonitor")

    def __init__(self, period_s: float = 2.0) -> None:
        super().__init__(daemon=True, name="wmi-sensors")
        self.period_s = period_s
        self.data: dict[str, Optional[float]] = {}
        self.source = ""
        self._stop = threading.Event()

    def run(self) -> None:
        try:
            import pythoncom  # noqa: F401  (pywin32)
            import win32com.client
        except ImportError:
            return
        pythoncom.CoInitialize()
        try:
            while not self._stop.is_set():
                try:
                    self._poll(win32com.client)
                except Exception:
                    self.data = {}
                self._stop.wait(self.period_s)
        finally:
            pythoncom.CoUninitialize()

    # -- coleta ---------------------------------------------------------
    def _poll(self, client) -> None:
        for ns in self.NAMESPACES:
            try:
                svc = client.GetObject(f"winmgmts:\\\\.\\root\\{ns}")
                sensors = list(svc.ExecQuery(
                    "SELECT Name, Value, SensorType, Identifier FROM Sensor"))
            except Exception:
                continue
            if not sensors:
                continue
            self.source = ns
            self.data = self._from_hwmonitor(sensors)
            return

        # fallback ACPI (raramente presente em desktops)
        try:
            svc = client.GetObject("winmgmts:\\\\.\\root\\WMI")
            zones = list(svc.ExecQuery(
                "SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature"))
            if zones:
                temps = [z.CurrentTemperature / 10.0 - 273.15 for z in zones]
                self.source = "ACPI"
                self.data = {"cput": max(temps)}
                return
        except Exception:
            pass
        self.data = {}

    @staticmethod
    def _from_hwmonitor(sensors) -> dict[str, Optional[float]]:
        cpu_t: list[tuple[int, float]] = []
        gpu_t: list[tuple[int, float]] = []
        cpu_w: list[tuple[int, float]] = []
        gpu_load: list[float] = []
        vram_used: list[float] = []

        for s in sensors:
            try:
                name = (s.Name or "").lower()
                ident = (s.Identifier or "").lower()
                stype = s.SensorType or ""
                value = float(s.Value)
            except Exception:
                continue
            is_cpu = "/cpu" in ident or "/amdcpu" in ident or "/intelcpu" in ident
            is_gpu = "/gpu" in ident

            if stype == "Temperature":
                if is_cpu:
                    rank = 0 if "package" in name or "tctl" in name else 1
                    cpu_t.append((rank, value))
                elif is_gpu:
                    rank = 0 if "core" in name or "hot" in name else 1
                    gpu_t.append((rank, value))
            elif stype == "Power" and is_cpu:
                rank = 0 if "package" in name else 1
                cpu_w.append((rank, value))
            elif stype == "Load" and is_gpu and "core" in name:
                gpu_load.append(value)
            elif stype in ("SmallData", "Data") and is_gpu and "memory used" in name:
                vram_used.append(value / 1024.0 if value > 128 else value)

        def best(pairs: list[tuple[int, float]]) -> Optional[float]:
            if not pairs:
                return None
            pairs.sort(key=lambda p: (p[0], -p[1]))
            return pairs[0][1]

        out: dict[str, Optional[float]] = {
            "cput": best(cpu_t),
            "gput": best(gpu_t),
            "cpu_pwr": best(cpu_w),
        }
        if gpu_load:
            out["gpu"] = max(gpu_load)
        if vram_used:
            out["vram"] = max(vram_used)
        return out

    def stop(self) -> None:
        self._stop.set()


# ----------------------------------------------------------------- HWiNFO
class _HwinfoReader:
    """Le a memoria compartilhada do HWiNFO (somente leitura, sem driver nosso).

    Precisa de "Shared Memory Support" ligado nas configuracoes do HWiNFO.
    """

    NAME = "Global\\HWiNFO_SENS_SM2"
    SIGNATURE = 0x53695748          # "HWiS"
    TYPE_TEMP = 1
    TYPE_POWER = 5
    # deslocamentos dentro de _HWiNFO_SENSORS_READING_ELEMENT
    OFF_LABEL = 12
    OFF_UNIT = 268
    OFF_VALUE = 288

    def __init__(self) -> None:
        self.available = False
        self._mm: Optional[mmap.mmap] = None
        self._reading_off = 0
        self._reading_size = 0
        self._reading_count = 0
        self._last_try = 0.0

    def _open(self) -> bool:
        now = time.monotonic()
        if self._mm is not None:
            return True
        if now - self._last_try < 5.0:
            return False
        self._last_try = now
        try:
            head = mmap.mmap(-1, 4096, self.NAME, access=mmap.ACCESS_READ)
        except OSError:
            return False
        try:
            sig = struct.unpack_from("<I", head, 0)[0]
            if sig != self.SIGNATURE:
                return False
            r_off, r_size, r_count = struct.unpack_from("<III", head, 36)
        except struct.error:
            return False
        finally:
            head.close()
        if not r_size or not r_count or r_size < self.OFF_VALUE + 8:
            return False
        try:
            self._mm = mmap.mmap(-1, r_off + r_size * r_count, self.NAME,
                                 access=mmap.ACCESS_READ)
        except OSError:
            self._mm = None
            return False
        self._reading_off, self._reading_size, self._reading_count = r_off, r_size, r_count
        return True

    def read(self) -> dict[str, Optional[float]]:
        if not self._open():
            return {}
        cpu_t: list[tuple[int, float]] = []
        cpu_w: list[tuple[int, float]] = []
        try:
            for index in range(self._reading_count):
                base = self._reading_off + index * self._reading_size
                kind = struct.unpack_from("<I", self._mm, base)[0]
                if kind not in (self.TYPE_TEMP, self.TYPE_POWER):
                    continue
                raw = self._mm[base + self.OFF_LABEL:base + self.OFF_LABEL + 128]
                label = raw.split(b"\x00", 1)[0].decode("latin-1").lower()
                value = struct.unpack_from("<d", self._mm, base + self.OFF_VALUE)[0]
                if kind == self.TYPE_TEMP:
                    if "cpu package" in label or "tctl" in label or "cpu (tctl" in label:
                        cpu_t.append((0, value))
                    elif label.startswith("core ") or "cpu die" in label:
                        cpu_t.append((1, value))
                elif kind == self.TYPE_POWER:
                    if "cpu package power" in label or "cpu ppt" in label:
                        cpu_w.append((0, value))
                    elif "cpu" in label and "power" in label:
                        cpu_w.append((1, value))
        except (ValueError, struct.error, OSError):
            self.stop()
            return {}

        def best(pairs: list[tuple[int, float]]) -> Optional[float]:
            if not pairs:
                return None
            pairs.sort(key=lambda p: (p[0], -p[1]))
            return pairs[0][1]

        out = {"cput": best(cpu_t), "cpu_pwr": best(cpu_w)}
        self.available = any(v is not None for v in out.values())
        return out

    def stop(self) -> None:
        if self._mm is not None:
            try:
                self._mm.close()
            except (OSError, ValueError):
                pass
            self._mm = None
        self.available = False


# ------------------------------------------------------- MSI Afterburner
class _AfterburnerReader:
    """Le a memoria compartilhada do MSI Afterburner (somente leitura).

    Vantagem sobre o HWiNFO: quem joga normalmente ja tem o Afterburner
    aberto, e ele publica "CPU temperature" e "CPU power" prontos.
    """

    NAMES = ("MAHMSharedMemory", "Local\\MAHMSharedMemory")
    SIGNATURE = 0x4D41484D          # bytes "MHAM"
    OFF_VALUE = 1300                # depois dos 5 campos de 260 chars
    WANTED = {"cpu temperature": "cput", "cpu power": "cpu_pwr"}

    def __init__(self) -> None:
        self.available = False
        self._mm: Optional[mmap.mmap] = None
        self._header = 0
        self._entries = 0
        self._entry_size = 0
        self._last_try = 0.0

    def _open(self) -> bool:
        if self._mm is not None:
            return True
        now = time.monotonic()
        if now - self._last_try < 5.0:
            return False
        self._last_try = now
        for name in self.NAMES:
            try:
                head = mmap.mmap(-1, 4096, name, access=mmap.ACCESS_READ)
            except OSError:
                continue
            try:
                sig, _ver, header, entries, entry_size = struct.unpack_from("<IIIII", head, 0)
            except struct.error:
                head.close()
                continue
            head.close()
            if sig != self.SIGNATURE or not entries or entry_size < self.OFF_VALUE + 4:
                continue
            try:
                self._mm = mmap.mmap(-1, header + entries * entry_size, name,
                                     access=mmap.ACCESS_READ)
            except OSError:
                continue
            self._header, self._entries, self._entry_size = header, entries, entry_size
            return True
        return False

    def read(self) -> dict[str, Optional[float]]:
        if not self._open():
            return {}
        out: dict[str, Optional[float]] = {}
        try:
            for index in range(self._entries):
                base = self._header + index * self._entry_size
                name = self._mm[base:base + 260].split(b"\x00", 1)[0].decode("latin-1").lower()
                key = self.WANTED.get(name)
                if key is None:
                    continue
                value = struct.unpack_from("<f", self._mm, base + self.OFF_VALUE)[0]
                # sensores sem leitura vem como FLT_MAX
                if 0 < value < 1e6:
                    out[key] = value
        except (ValueError, struct.error, OSError):
            self.stop()
            return {}
        self.available = bool(out)
        return out

    def stop(self) -> None:
        if self._mm is not None:
            try:
                self._mm.close()
            except (OSError, ValueError):
                pass
            self._mm = None
        self.available = False


# -------------------------------------------------------------------- RTSS
class _RtssReader:
    """FPS a partir da memoria compartilhada do RivaTuner Statistics Server."""

    NAME = "RTSSSharedMemoryV2"
    SIGNATURE = 0x52545353  # 'RTSS'

    def __init__(self) -> None:
        self.available = False
        self._mm: Optional[mmap.mmap] = None
        self._entry_size = 0
        self._arr_offset = 0
        self._arr_size = 0
        self._last_try = 0.0

    def _open(self) -> bool:
        now = time.monotonic()
        if now - self._last_try < 5.0:
            return self._mm is not None
        self._last_try = now
        self._close()
        try:
            head = mmap.mmap(-1, 4096, self.NAME, access=mmap.ACCESS_READ)
        except OSError:
            return False
        try:
            sig, _ver, entry, off, size = struct.unpack_from("<IIIII", head, 0)
        except struct.error:
            head.close()
            return False
        if struct.unpack("<I", struct.pack(">I", sig))[0] != self.SIGNATURE and sig != self.SIGNATURE:
            head.close()
            return False
        head.close()
        if not entry or not size:
            return False
        try:
            self._mm = mmap.mmap(-1, off + size, self.NAME, access=mmap.ACCESS_READ)
        except OSError:
            self._mm = None
            return False
        self._entry_size, self._arr_offset, self._arr_size = entry, off, size
        return True

    def read(self) -> Optional[float]:
        if self._mm is None and not self._open():
            return None
        best: Optional[float] = None
        try:
            count = self._arr_size // self._entry_size
            for i in range(count):
                base = self._arr_offset + i * self._entry_size
                pid = struct.unpack_from("<I", self._mm, base)[0]
                if not pid:
                    continue
                t0, t1, frames = struct.unpack_from("<III", self._mm, base + 268)
                if t1 > t0 and frames:
                    fps = frames * 1000.0 / (t1 - t0)
                    if 0 < fps < 2000 and (best is None or fps > best):
                        best = fps
        except (ValueError, struct.error, OSError):
            self._close()
            return None
        self.available = best is not None
        return best

    def _close(self) -> None:
        if self._mm is not None:
            try:
                self._mm.close()
            except (OSError, ValueError):
                pass
            self._mm = None

    def stop(self) -> None:
        self._close()


# ------------------------------------------------------------------- hub
@dataclass
class Reading:
    value: Optional[float]
    ratio: float = 0.0


def _pdh_disk_instances() -> list[str]:
    """Instancias do objeto PhysicalDisk, ex.: ['0 C:', '1 F:', '_Total'].

    O nome do objeto e traduzido em Windows nao-ingles, entao ele e obtido
    pelo indice 234 antes de enumerar.
    """
    try:
        pdh = ctypes.WinDLL("pdh")
    except OSError:
        return []
    size = wintypes.DWORD(0)
    pdh.PdhLookupPerfNameByIndexW(None, 234, None, ctypes.byref(size))
    if not size.value:
        return []
    name = ctypes.create_unicode_buffer(size.value + 1)
    size.value = len(name)
    if pdh.PdhLookupPerfNameByIndexW(None, 234, name, ctypes.byref(size)) != 0:
        return []

    counters_len = wintypes.DWORD(0)
    inst_len = wintypes.DWORD(0)
    pdh.PdhEnumObjectItemsW(None, None, name.value, None, ctypes.byref(counters_len),
                            None, ctypes.byref(inst_len), 400, 0)
    if not inst_len.value:
        return []
    counters = ctypes.create_unicode_buffer(counters_len.value + 2)
    instances = ctypes.create_unicode_buffer(inst_len.value + 2)
    if pdh.PdhEnumObjectItemsW(None, None, name.value, counters, ctypes.byref(counters_len),
                               instances, ctypes.byref(inst_len), 400, 0) != 0:
        return []
    return [item for item in instances[:inst_len.value].split("\x00") if item]


def _open_disk_counters() -> list[tuple[str, "_PdhCounter"]]:
    """Um contador por disco fisico, rotulado pela letra da unidade."""
    disks: list[tuple[str, _PdhCounter]] = []
    for instance in _pdh_disk_instances():
        if instance == "_Total":
            continue
        letters = [part for part in instance.split() if part.endswith(":")]
        label = letters[0] if letters else instance.split()[0]
        counter = _PdhCounter(rf"\PhysicalDisk({instance})\% Disk Time")
        if counter.ok:
            disks.append((label, counter))
    return disks


GPU_KEYS = ("gpu", "gput", "vram", "pwr")
EXTERNAL_KEYS = ("cput", "pwr")     # dependem de LibreHardwareMonitor / HWiNFO


class SensorHub:
    """Agrega todas as fontes e entrega um dicionario de leituras.

    Cada fonte so e ligada quando a metrica correspondente esta selecionada:
    nada de processos ou leituras em segundo plano que o usuario nao pediu.
    """

    def __init__(self, selected: list[str] | None = None) -> None:
        self._nvidia: Optional[_NvidiaReader] = None
        self._wmi: Optional[_WmiReader] = None
        self._hwinfo: Optional[_HwinfoReader] = None
        self._afterburner: Optional[_AfterburnerReader] = None
        self._rtss: Optional[_RtssReader] = None
        self._disk = _PdhCounter(r"\PhysicalDisk(_Total)\% Disk Time")
        self._disks = _open_disk_counters()
        self.disk_parts: list[tuple[str, float]] = []

        self.ram_total = psutil.virtual_memory().total / GIB
        self.vram_total = 8.0
        self._net_last = psutil.net_io_counters()
        self._net_time = time.monotonic()
        self._disk_last = psutil.disk_io_counters()
        psutil.cpu_percent(None)  # inicializa a linha de base
        self.values: dict[str, Optional[float]] = {}
        self.selected: list[str] = []
        self.set_selected(selected or [])

    # ------------------------------------------------------------- fontes
    def set_selected(self, keys: list[str]) -> None:
        self.selected = list(keys)
        self._toggle_gpu(any(k in keys for k in GPU_KEYS))
        self._toggle_external(any(k in keys for k in EXTERNAL_KEYS))
        self._toggle_fps("fps" in keys)

    def _toggle_gpu(self, on: bool) -> None:
        if on and self._nvidia is None:
            self._nvidia = _NvidiaReader()
            self._nvidia.start()
        elif not on and self._nvidia is not None:
            self._nvidia.stop()
            self._nvidia = None

    def _toggle_external(self, on: bool) -> None:
        if on:
            if self._wmi is None:
                self._wmi = _WmiReader()
                self._wmi.start()
            if self._hwinfo is None:
                self._hwinfo = _HwinfoReader()
            if self._afterburner is None:
                self._afterburner = _AfterburnerReader()
        else:
            if self._wmi is not None:
                self._wmi.stop()
                self._wmi = None
            if self._hwinfo is not None:
                self._hwinfo.stop()
                self._hwinfo = None
            if self._afterburner is not None:
                self._afterburner.stop()
                self._afterburner = None

    def _toggle_fps(self, on: bool) -> None:
        if on and self._rtss is None:
            self._rtss = _RtssReader()
        elif not on and self._rtss is not None:
            self._rtss.stop()
            self._rtss = None

    # ------------------------------------------------------------ escala
    def scale_for(self, spec: MetricSpec) -> float:
        if spec.key == "ram":
            return max(1.0, self.ram_total)
        if spec.key == "vram":
            return max(1.0, self.vram_total)
        return spec.scale

    def available(self, key: str) -> bool:
        return self.values.get(key) is not None

    def source_note(self) -> str:
        gpu = "nvidia-smi" if (self._nvidia and self._nvidia.available) else "--"
        if self._hwinfo and self._hwinfo.available:
            temp = "HWiNFO"
        elif self._afterburner and self._afterburner.available:
            temp = "Afterburner"
        elif self._wmi and self._wmi.source:
            temp = self._wmi.source.replace("HardwareMonitor", "HM")
        else:
            temp = "--"
        fps = "RTSS" if (self._rtss and self._rtss.available) else "--"
        return f"GPU: {gpu}  |  Temp: {temp}  |  FPS: {fps}"

    # ------------------------------------------------------------ coleta
    def poll(self) -> dict[str, Optional[float]]:
        out: dict[str, Optional[float]] = {}

        out["cpu"] = psutil.cpu_percent(None)

        mem = psutil.virtual_memory()
        out["ram"] = mem.used / GIB

        now = time.monotonic()
        net = psutil.net_io_counters()
        dt = max(1e-3, now - self._net_time)
        delta = (net.bytes_sent - self._net_last.bytes_sent) + (net.bytes_recv - self._net_last.bytes_recv)
        out["net"] = max(0.0, delta * 8.0 / 1e6 / dt)
        self._net_last, self._net_time = net, now

        disk = self._disk.read()
        if disk is None:
            disk = self._disk_fallback(dt)
        out["disk"] = disk
        # uma barra por disco fisico quando houver mais de um
        self.disk_parts = [(letter, (counter.read() or 0.0) / 100.0)
                           for letter, counter in self._disks] if len(self._disks) > 1 else []

        nv = self._nvidia.data if self._nvidia else {}
        if nv:
            out["gpu"] = nv.get("gpu")
            out["gput"] = nv.get("gput")
            out["vram"] = nv.get("vram")
            out["pwr"] = nv.get("pwr")
            if nv.get("vram_total"):
                self.vram_total = nv["vram_total"]

        # HWiNFO tem prioridade sobre o WMI: e mais rapido e mais detalhado
        external: dict[str, Optional[float]] = {}
        if self._wmi and self._wmi.data:
            external.update({k: v for k, v in self._wmi.data.items() if v is not None})
        if self._afterburner:
            external.update({k: v for k, v in self._afterburner.read().items() if v is not None})
        if self._hwinfo:
            external.update({k: v for k, v in self._hwinfo.read().items() if v is not None})

        for key in ("cput", "gput", "gpu", "vram"):
            if out.get(key) is None and external.get(key) is not None:
                out[key] = external[key]
        if external.get("cpu_pwr") is not None:
            out["pwr"] = (out.get("pwr") or 0.0) + external["cpu_pwr"]

        out["fps"] = self._rtss.read() if self._rtss else None

        for spec in METRICS:
            out.setdefault(spec.key, None)
        self.values = out
        return out

    def _disk_fallback(self, dt: float) -> Optional[float]:
        try:
            cur = psutil.disk_io_counters()
        except Exception:
            return None
        if cur is None or self._disk_last is None:
            self._disk_last = cur
            return None
        busy_ms = (cur.read_time - self._disk_last.read_time) + (cur.write_time - self._disk_last.write_time)
        self._disk_last = cur
        return max(0.0, min(100.0, busy_ms / (dt * 1000.0) * 100.0))

    def stop(self) -> None:
        self._toggle_gpu(False)
        self._toggle_external(False)
        self._toggle_fps(False)
