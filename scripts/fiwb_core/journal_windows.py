"""Windows local journal files protected by the current user's DACL and an OS lock."""

from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as win
import msvcrt
import os
from pathlib import Path
import re
import stat

from .journal_store import JournalError


_kernel = ct.WinDLL("kernel32", use_last_error=True)
_security = ct.WinDLL("advapi32", use_last_error=True)
_pointer = ct.c_void_p
_ppointer = ct.POINTER(_pointer)
_pdword = ct.POINTER(win.DWORD)


def _bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


_process = _bind(_kernel, "GetCurrentProcess", win.HANDLE)
_close = _bind(_kernel, "CloseHandle", win.BOOL, win.HANDLE)
_free = _bind(_kernel, "LocalFree", _pointer, _pointer)
_mkdir = _bind(_kernel, "CreateDirectoryW", win.BOOL, win.LPCWSTR, _pointer)
_create = _bind(_kernel, "CreateFileW", win.HANDLE, win.LPCWSTR, win.DWORD, win.DWORD,
                _pointer, win.DWORD, win.DWORD, win.HANDLE)
_move = _bind(_kernel, "MoveFileExW", win.BOOL, win.LPCWSTR, win.LPCWSTR, win.DWORD)
_open_token = _bind(_security, "OpenProcessToken", win.BOOL, win.HANDLE, win.DWORD, ct.POINTER(win.HANDLE))
_token_info = _bind(_security, "GetTokenInformation", win.BOOL, win.HANDLE, win.DWORD, _pointer, win.DWORD, _pdword)
_sid_string = _bind(_security, "ConvertSidToStringSidW", win.BOOL, _pointer, ct.POINTER(win.LPWSTR))
_make_descriptor = _bind(_security, "ConvertStringSecurityDescriptorToSecurityDescriptorW", win.BOOL,
                         win.LPCWSTR, win.DWORD, _ppointer, _pdword)
_get_descriptor = _bind(_security, "GetNamedSecurityInfoW", win.DWORD, win.LPWSTR, win.DWORD, win.DWORD,
                        _ppointer, _ppointer, _ppointer, _ppointer, _ppointer)
_descriptor_string = _bind(_security, "ConvertSecurityDescriptorToStringSecurityDescriptorW", win.BOOL,
                           _pointer, win.DWORD, win.DWORD, ct.POINTER(win.LPWSTR), _pdword)

_INVALID_HANDLE = _pointer(-1).value
_OWNER_DACL = 0x5


class _SecurityAttributes(ct.Structure):
    _fields_ = [("length", win.DWORD), ("descriptor", _pointer), ("inherit_handle", win.BOOL)]


def _check(value):
    if not value:
        raise ct.WinError(ct.get_last_error())


def _describe_sid(sid):
    description = win.LPWSTR()
    _check(_sid_string(sid, ct.byref(description)))
    try:
        return description.value
    finally:
        _free(ct.cast(description, _pointer))


def _current_sid():
    token = win.HANDLE()
    _check(_open_token(_process(), 0x8, ct.byref(token)))  # TOKEN_QUERY
    try:
        size = win.DWORD()
        _token_info(token, 1, None, 0, ct.byref(size))  # TokenUser
        if size.value == 0:
            raise ct.WinError(ct.get_last_error())
        data = ct.create_string_buffer(size.value)
        _check(_token_info(token, 1, data, size.value, ct.byref(size)))
        return _describe_sid(ct.cast(data, _ppointer)[0])
    finally:
        _close(token)


def _create_directory(path, sid):
    descriptor = _pointer()
    private = f"O:{sid}D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)"
    _check(_make_descriptor(private, 1, ct.byref(descriptor), None))
    try:
        attributes = _SecurityAttributes(ct.sizeof(_SecurityAttributes), descriptor, False)
        _check(_mkdir(str(path), ct.byref(attributes)))
    finally:
        _free(descriptor)


def _security_description(path):
    descriptor = _pointer()
    owner = _pointer()
    error = _get_descriptor(str(path), 1, _OWNER_DACL, ct.byref(owner), None, None, None, ct.byref(descriptor))
    if error:
        raise ct.WinError(error)
    try:
        sddl = win.LPWSTR()
        _check(_descriptor_string(descriptor, 1, 0x4, ct.byref(sddl), None))  # DACL_SECURITY_INFORMATION
        try:
            return _describe_sid(owner), sddl.value
        finally:
            _free(ct.cast(sddl, _pointer))
    finally:
        _free(descriptor)


def _private(path, sid, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise JournalError("storage_error")
    if not directory and info.st_nlink != 1:
        raise JournalError("storage_error")
    owner, description = _security_description(path)
    _, marker, dacl = description.partition("D:")
    if owner != sid or not marker:
        raise JournalError("storage_error")
    parsed = re.fullmatch(r"[AIPR]*(\([^()]+\))(\([^()]+\))", dacl)
    if parsed is None or (directory and not dacl.startswith("P")):
        raise JournalError("storage_error")
    expected_flags = {"OICI"} if directory else {"ID", ""}
    expected_users = {"SY" if sid == "S-1-5-18" else sid, "SY"}
    allowed = {f"(A;{flags};FA;;;{who})" for flags in expected_flags for who in expected_users}
    if any(ace not in allowed for ace in parsed.groups()):
        raise JournalError("storage_error")
    if {ace.rpartition(";")[2][:-1] for ace in parsed.groups()} != expected_users:
        raise JournalError("storage_error")


def _handle(path, access, share, disposition, attributes):
    handle = _create(str(path), access, share, None, disposition, attributes, None)
    if handle == _INVALID_HANDLE:
        raise ct.WinError(ct.get_last_error())
    return handle


class _Directory:
    def __init__(self, path, sid):
        self.path = path
        self.sid = sid

    def open(self, name, flags):
        path = self.path / name
        mode = flags & (os.O_WRONLY | os.O_RDWR)
        access = {os.O_RDONLY: 0x80000000, os.O_WRONLY: 0x40000000, os.O_RDWR: 0xC0000000}[mode]
        disposition = 3  # OPEN_EXISTING
        if flags & os.O_CREAT:
            disposition = 1 if flags & os.O_EXCL else 4  # CREATE_NEW, OPEN_ALWAYS
        share = 0x3 if name.endswith(".lock") else 0x7  # Allow replacing a record open for read.
        handle = _handle(path, access, share, disposition, 0x00200000)  # FILE_FLAG_OPEN_REPARSE_POINT
        try:
            _private(path, self.sid)
            return msvcrt.open_osfhandle(handle, mode | os.O_BINARY)
        except BaseException:
            _close(handle)
            raise

    def lock(self, fd):
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)

    def replace(self, temporary, name):
        _check(_move(str(self.path / temporary), str(self.path / name), 0x9))  # Replace and write through.

    def remove(self, name):
        (self.path / name).unlink()

    def list(self):
        return os.listdir(self.path)


@contextmanager
def open_directory(path: Path, create):
    sid = _current_sid()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _create_directory(path, sid)
        except FileExistsError:
            pass
    try:
        handle = _handle(path, 0x80000000, 0x3, 3, 0x02200000)  # Directory handle, no reparse traversal.
    except FileNotFoundError:
        if create:
            raise
        yield None
        return
    try:
        _private(path, sid, directory=True)
        yield _Directory(path, sid)
    finally:
        _close(handle)
