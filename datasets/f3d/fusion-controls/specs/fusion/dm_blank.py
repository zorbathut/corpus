# SPDX-License-Identifier: CC0-1.0
"""Blank the unused bytes of the material packages in an exported .f3d file.

A .f3d file is a ZIP archive, and each .protein member in it is a ZIP archive again.
Its two instance streams consist of 136-byte pages after a 16-byte header. The last
page of a record states how many of its 128 body bytes it uses. The other bytes
carry no data, and this script sets them to zero. All other members keep their
stored bytes.

    python dm_blank.py FILE.f3d [FILE.f3d ...]      blank the files in place
    python dm_blank.py --check FILE.f3d [...]       only report bytes that are not blank

It needs a Zstandard module: Python 3.14 has one, or the package `zstandard`.
"""
import os, struct, sys, zlib

STREAMS = ('InstanceProperties.bin', 'DefinitionIteratorProperties.bin')
HEADER, PAGE, BODY = 16, 136, 8
STORED, DEFLATE, ZSTD = 0, 8, 93


class BlankError(Exception):
    pass


def _zstd():
    try:
        from compression import zstd
        return zstd.decompress, zstd.compress
    except ImportError:
        pass
    try:
        import zstandard
        return (lambda b: zstandard.ZstdDecompressor().decompressobj().decompress(b)), (lambda b: zstandard.ZstdCompressor().compress(b))
    except ImportError:
        raise BlankError('no Zstandard module: use Python 3.14 or install the package zstandard')


def _unpack(method, data):
    if method == STORED:
        return data
    if method == DEFLATE:
        return zlib.decompress(data, -15)
    if method == ZSTD:
        return _zstd()[0](data)
    raise BlankError('compression method %d' % method)


def _pack(method, data):
    if method == STORED:
        return data
    if method == DEFLATE:
        c = zlib.compressobj(6, zlib.DEFLATED, -15)
        return c.compress(data) + c.flush()
    return _zstd()[1](data)


def edit_zip(blob, edit):
    """`blob` with each member replaced by `edit(name, content)`, which returns None to keep
    the member. Kept members, their order and all other fields stay byte for byte."""
    end = blob.rfind(b'PK\x05\x06')
    if end < 0:
        raise BlankError('no ZIP directory')
    count, size, at = struct.unpack_from('<HII', blob, end + 10)
    if 0xFFFF == count or 0xFFFFFFFF in (size, at):
        raise BlankError('a ZIP64 archive')
    entries = []
    pos = at
    for _ in range(count):
        if blob[pos:pos + 4] != b'PK\x01\x02':
            raise BlankError('a broken ZIP directory')
        n, x, c = struct.unpack_from('<HHH', blob, pos + 28)
        entries.append((pos, 46 + n + x + c, struct.unpack_from('<I', blob, pos + 42)[0], blob[pos + 46:pos + 46 + n].decode('utf-8')))
        pos += 46 + n + x + c
    order = sorted(e[2] for e in entries)
    stops = dict(zip(order, order[1:] + [at]))
    if len(stops) != len(entries):
        raise BlankError('two directory entries for one member')
    out, central, changed = bytearray(blob[:order[0]] if order else b''), {}, False
    for head, length, start, name in sorted(entries, key=lambda e: e[2]):
        local, stop = bytearray(blob[start:stops[start]]), stops[start]
        entry = bytearray(blob[head:head + length])
        flags, method = struct.unpack_from('<HH', entry, 8)
        packed, plain = struct.unpack_from('<II', entry, 20)
        body = 30 + sum(struct.unpack_from('<HH', local, 26))
        content = None
        if not name.endswith('/') and edit.wants(name):
            if flags & 1 or 0xFFFFFFFF in (packed, plain):
                raise BlankError('%s is encrypted or too large' % name)
            old = _unpack(method, bytes(local[body:body + packed]))
            if len(old) != plain or zlib.crc32(old) != struct.unpack_from('<I', entry, 16)[0]:
                raise BlankError('%s does not match its checksum' % name)
            content = edit(name, old)
        if content is not None:
            changed = True
            new = _pack(method, content)
            numbers = struct.pack('<III', zlib.crc32(content), len(new), len(content))
            entry[16:28] = numbers
            tail = local[body + packed:]
            if flags & 8:
                # The sizes follow the data, behind an optional signature.
                sign = 4 if tail[:4] == b'PK\x07\x08' else 0
                tail[sign:sign + 12] = numbers
            else:
                local[14:26] = numbers
            local = local[:body] + new + tail
        struct.pack_into('<I', entry, 42, len(out))
        out += local
        central[head] = entry
    if not changed:
        return blob
    new_at = len(out)
    for head in sorted(central):
        out += central[head]
    tail = bytearray(blob[pos:])
    struct.pack_into('<II', tail, end - pos + 12, len(out) - new_at, new_at)
    return bytes(out + tail)


def slack(stream):
    """The (start, stop) of the unused bytes of each last page."""
    if len(stream) < HEADER + PAGE or (len(stream) - HEADER) % PAGE or struct.unpack_from('<H', stream, 0)[0] != PAGE:
        raise BlankError('a stream without whole pages')
    spans = []
    for at in range(HEADER, len(stream), PAGE):
        following, used = struct.unpack_from('<iH', stream, at)
        if used > PAGE - BODY:
            raise BlankError('a page that uses %d bytes' % used)
        if following == -1:
            spans.append((at + BODY + used, at + PAGE))
        elif used != PAGE - BODY:
            raise BlankError('a page inside a record that is not full')
    return spans


class _Streams:
    def __init__(self):
        self.found = 0

    def wants(self, name):
        return name.rsplit('/', 1)[-1] in STREAMS

    def __call__(self, name, content):
        new = bytearray(content)
        for start, stop in slack(content):
            self.found += (stop - start) - content[start:stop].count(0)
            new[start:stop] = bytes(stop - start)
        return bytes(new) if new != content else None


class _Packages:
    def __init__(self):
        self.streams, self.packages = _Streams(), 0

    def wants(self, name):
        return name.lower().endswith('.protein')

    def __call__(self, name, content):
        self.packages += 1
        new = edit_zip(content, self.streams)
        return new if new != content else None


def blank_bytes(blob):
    """The blanked file, the number of material packages, and the number of bytes that were not blank."""
    edit = _Packages()
    new = edit_zip(blob, edit)
    return new, edit.packages, edit.streams.found


def blank_file(path):
    """Blank `path` in place and return {'packages', 'bytes'}."""
    with open(path, 'rb') as fh:
        old = fh.read()
    new, packages, found = blank_bytes(old)
    if blank_bytes(new)[2]:
        raise BlankError('bytes are left')
    if new != old:
        part = path + '.part'
        with open(part, 'wb') as fh:
            fh.write(new)
        os.replace(part, path)
    return {'packages': packages, 'bytes': found}


def main(args):
    check = args[:1] == ['--check']
    left = 0
    for path in args[1:] if check else args:
        if check:
            with open(path, 'rb') as fh:
                _, packages, found = blank_bytes(fh.read())
            left += found
        else:
            r = blank_file(path)
            packages, found = r['packages'], r['bytes']
        print('%s: %d packages, %d bytes %s' % (os.path.basename(path), packages, found, 'not blank' if check else 'blanked'))
    return 1 if left else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
