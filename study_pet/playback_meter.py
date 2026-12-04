"""Best-effort Windows render-device peak meter; no audio samples are captured."""
import ctypes
import sys
from ctypes import wintypes
from uuid import UUID


class GUID(ctypes.Structure):
    _fields_=[('Data1',wintypes.DWORD),('Data2',wintypes.WORD),('Data3',wintypes.WORD),
             ('Data4',ctypes.c_ubyte*8)]

    def __init__(self,value):
        super().__init__();raw=UUID(value).bytes_le
        ctypes.memmove(ctypes.byref(self),raw,16)


def _method(pointer,index,restype,*argtypes):
    address=ctypes.cast(pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents[index]
    return ctypes.WINFUNCTYPE(restype,ctypes.c_void_p,*argtypes)(address)


def _release(pointer):
    if pointer:_method(pointer,2,wintypes.ULONG)(pointer)


class PlaybackMeter:
    def __init__(self):
        self._ole = None
        self._initialized = False
        self._owns_initialization = False

    def start(self):
        if self._initialized:return True
        if sys.platform!='win32':return False
        try:
            self._ole=ctypes.WinDLL('ole32')
            self._ole.CoInitializeEx.argtypes=[ctypes.c_void_p,wintypes.DWORD]
            self._ole.CoInitializeEx.restype=ctypes.c_long
            result=self._ole.CoInitializeEx(None,0)  # COINIT_MULTITHREADED
            self._owns_initialization = result in (0, 1)
            # RPC_E_CHANGED_MODE means COM is already usable in this thread's STA.
            self._initialized = self._owns_initialization or result == -2147417850
            return self._initialized
        except (OSError,AttributeError):return False

    def peak(self):
        if not self._initialized:return None
        enumerator=device=meter=ctypes.c_void_p()
        try:
            enumerator=ctypes.c_void_p();device=ctypes.c_void_p();meter=ctypes.c_void_p()
            clsid=GUID('BCDE0395-E52F-467C-8E3D-C4579291692E')
            iid_enum=GUID('A95664D2-9614-4F35-A746-DE8DB63617E6')
            iid_meter=GUID('C02216F6-8C67-4B5B-9D00-D008E73E0064')
            self._ole.CoCreateInstance.argtypes=[ctypes.POINTER(GUID),ctypes.c_void_p,wintypes.DWORD,
                ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)]
            self._ole.CoCreateInstance.restype=ctypes.c_long
            if self._ole.CoCreateInstance(ctypes.byref(clsid),None,1,ctypes.byref(iid_enum),ctypes.byref(enumerator))<0:return None
            if _method(enumerator,4,ctypes.c_long,ctypes.c_int,ctypes.c_int,
                       ctypes.POINTER(ctypes.c_void_p))(enumerator,0,1,ctypes.byref(device))<0:return None
            if _method(device,3,ctypes.c_long,ctypes.POINTER(GUID),wintypes.DWORD,ctypes.c_void_p,
                       ctypes.POINTER(ctypes.c_void_p))(device,ctypes.byref(iid_meter),1,None,ctypes.byref(meter))<0:return None
            value=ctypes.c_float()
            if _method(meter,3,ctypes.c_long,ctypes.POINTER(ctypes.c_float))(meter,ctypes.byref(value))<0:return None
            return max(0.,min(1.,float(value.value)))
        except (OSError,ValueError,AttributeError,ctypes.ArgumentError):return None
        finally:
            _release(meter);_release(device);_release(enumerator)

    def close(self):
        if self._owns_initialization:self._ole.CoUninitialize()
        self._owns_initialization = False
        self._initialized=False


def system_playback_peak():
    """One-shot helper for diagnostics; worker uses one COM apartment per thread."""
    meter=PlaybackMeter()
    try:
        meter.start();return meter.peak()
    finally:meter.close()
