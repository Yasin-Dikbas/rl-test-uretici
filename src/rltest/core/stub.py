"""Test double for parameters that expect an object of an unknown class.

This file is also copied into containers and generated tests, so it has no
dependencies and stays compatible with Python 3.5.
"""


class Stub:
    """Accepts any attribute, call or iteration and answers deterministically."""

    def __init__(self, size=1, **attributes):
        self.__dict__["_size"] = size
        self.__dict__["_attributes"] = attributes

    def __repr__(self):
        parts = [repr(self._size)]
        parts += ["{}={!r}".format(*item) for item in sorted(self._attributes.items())]
        return "Stub({})".format(", ".join(parts))

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._attributes.setdefault(name, Stub(self._size))

    def __setattr__(self, name, value):
        self._attributes[name] = value

    def __call__(self, *args, **kwargs):
        return Stub(self._size)

    def __iter__(self):
        return iter([Stub(0) for _ in range(self._size)])

    def __getitem__(self, key):
        if isinstance(key, int) and key >= self._size:
            raise IndexError(key)
        return Stub(self._size)

    def __setitem__(self, key, value):
        pass

    def __contains__(self, item):
        return self._size > 0

    def __len__(self):
        return self._size

    def __bool__(self):
        return self._size > 0

    def __eq__(self, other):
        return isinstance(other, Stub) and repr(self) == repr(other)

    def __hash__(self):
        return hash(self._size)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False
