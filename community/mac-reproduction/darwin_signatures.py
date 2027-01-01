# SPDX-License-Identifier: Apache-2.0
"""Read only static code signatures using the system Security framework."""
from contextlib import ExitStack
from ctypes import (CDLL, POINTER, byref, c_bool, c_char_p, c_int, c_int64, c_long,
                    c_uint, c_void_p)
import os
import re

# Security.framework headers CSCommon.h, SecStaticCode.h and SecCode.h.
NO_NETWORK = 1 << 29
ALL_ARCHITECTURES = 1 << 0
STRICT = 1 << 4
ADHOC = 0x2
HARDENED = 0x10000

# Apple TN3127, the Developer ID Application branch of Xcode's requirement.
DEVELOPER_ID = ("anchor apple generic"
                " and certificate 1[field.1.2.840.113635.100.6.2.6] exists"
                " and certificate leaf[field.1.2.840.113635.100.6.1.13] exists")


def function(lib, name, result, *arguments):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = arguments
    return fn


def inspect(path, team=None):
    if team is not None and not re.fullmatch("[A-Z0-9]{10}", team):
        raise ValueError("expected a ten character Apple Team ID")
    core = CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    security = CDLL("/System/Library/Frameworks/Security.framework/Security")
    ref = c_void_p
    release = function(core, "CFRelease", None, ref)
    url = function(core, "CFURLCreateFromFileSystemRepresentation", ref, ref, c_char_p, c_long, c_bool)
    string = function(core, "CFStringCreateWithCString", ref, ref, c_char_p, c_uint)
    value = function(core, "CFDictionaryGetValue", ref, ref, ref)
    number = function(core, "CFNumberGetValue", c_bool, ref, c_long, POINTER(c_int64))
    create = function(security, "SecStaticCodeCreateWithPath", c_int, ref, c_uint, POINTER(ref))
    validate = function(security, "SecStaticCodeCheckValidity", c_int, ref, c_uint, ref)
    info = function(security, "SecCodeCopySigningInformation", c_int, ref, c_uint, POINTER(ref))
    require = function(security, "SecRequirementCreateWithString", c_int, ref, c_uint, POINTER(ref))

    with ExitStack() as stack:
        def owned(obj):
            if not obj:
                raise ValueError("missing Core Foundation object")
            stack.callback(release, obj)
            return obj

        def copy(api, obj, flags=0):
            out = ref()
            status = api(obj, flags, byref(out))
            if status:
                raise ValueError(f"{api.__name__} returned OSStatus {status}")
            return owned(out)

        name = os.fsencode(path)
        code = copy(create, owned(url(None, name, len(name), False)))
        flags = NO_NETWORK | STRICT | ALL_ARCHITECTURES
        status = validate(code, flags, None)
        if status:
            return dict(signature="invalid or unsigned", status=status, developer_id=False)
        # Only generic on-disk flags. No certificate discovery or trust construction.
        details = copy(info, code)
        bits = c_int64()
        key = ref.in_dll(security, "kSecCodeInfoFlags")
        encoded = value(details, key)
        if not encoded or not number(encoded, 4, byref(bits)):  # kCFNumberSInt64Type
            raise ValueError("missing code signature flags")
        adhoc = bool(bits.value & ADHOC)
        policy = DEVELOPER_ID
        if team:
            policy += f' and certificate leaf[subject.OU] = "{team}"'
        rule = copy(require, owned(string(None, policy.encode(), 0x08000100)))  # kCFStringEncodingUTF8
        check = validate(code, flags, rule)
        matched = check == 0 and not adhoc
        return dict(signature="ad hoc" if adhoc else "certificate", status=status,
                    hardened_runtime=bool(bits.value & HARDENED),
                    requirement_status=check, developer_id=matched)
