"""NumPy 2 compatibility for hdf5storage (added by Mostafa, 2026-12-10).

hdf5storage 0.1.x (used to write the .mat input files) still refers to NumPy aliases that NumPy 2.0 removed
(np.unicode_, np.string_, np.float_, ...). This module puts those aliases back, only where they are missing, so
hdf5storage works with NumPy 1 and NumPy 2. It must be imported before hdf5storage. Nothing changes with NumPy 1.
"""
import numpy as np

_ALIASES = {
    "unicode_": "str_",
    "string_": "bytes_",
    "float_": "float64",
    "complex_": "complex128",
    "cfloat": "complex128",
    "longfloat": "longdouble",
    "singlecomplex": "complex64",
    "clongfloat": "clongdouble",
    "longcomplex": "clongdouble",
    "bool8": "bool_",
    "int0": "intp",
    "uint0": "uintp",
    "object0": "object_",
    "str0": "str_",
    "bytes0": "bytes_",
    "void0": "void",
}

for _old, _new in _ALIASES.items():
    if not hasattr(np, _old) and hasattr(np, _new):
        setattr(np, _old, getattr(np, _new))
