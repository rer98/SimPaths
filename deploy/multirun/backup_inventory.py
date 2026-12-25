"""(C) Copyright 2026, by Ross Richardson

Private disk-backed path indexes and sequential, checksummed backup inventories.
SQLite files are local scratch. Only typed JSON records enter a recovery archive.
@author ross richardson
"""
from collections.abc import MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from itertools import count
from pathlib import Path
import hashlib
import json
import math
import os
import sqlite3
import tempfile

from .artifacts import ArtifactError
from .backup_files import has_space, name, open_file
from .releases import atomic_json

FORMAT = 'simpaths.backup.indexed.v1'
FILENAME = 'inventory.jsonl'
# A record holds one scalar or one relative path and its receipt.
RECORD_BYTES = 128 * 1024


_workspace = ContextVar('backup_inventory_workspace', default=None)


@contextmanager
def workspace(parent):
    """Place scratch indexes on the selected writable backup/restore filesystem."""
    if _workspace.get() is not None:
        yield
        return
    if not has_space(parent):
        raise ArtifactError('Insufficient free space for backup inventory')
    with tempfile.TemporaryDirectory(prefix='.inventory-', dir=parent) as directory:
        # Multiple subtrees share one page cache and one descriptor. SQLite
        # keeps the open inode available for returned read views on Linux.
        db = database(Path(directory)/'paths.sqlite')
        token = _workspace.set(Scratch(db,Path(parent)))
        try:
            yield
        finally:
            _workspace.reset(token)


class Scratch:
    """Recheck filesystem headroom as the private index grows."""
    def __init__(self,db,parent):
        self.db=db
        self.serial=count()
        self.parent=parent
        self.remaining=0

    def account(self,amount):
        self.remaining-=amount
        if self.remaining<=0:
            if not has_space(self.parent,1024**2):
                raise ArtifactError('Insufficient free space for backup inventory')
            self.remaining=512*1024


def database(path):
    db = sqlite3.connect(path)
    db.execute('PRAGMA cache_size=-1024')
    db.execute('PRAGMA journal_mode=OFF')
    db.execute('CREATE TABLE entries (key BLOB PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID')
    return db


class DiskMap(MutableMapping):
    """An ordered set or map in a private B-tree, optionally viewed below a prefix."""

    def __init__(self, db=None, prefix=b''):
        if db is None:
            active = _workspace.get()
            if active is None:
                db = database('')  # Automatically removed temporary database.
            else:
                db = active.db
                prefix = str(next(active.serial)).encode()+b'/'
        self.db = db
        self.prefix = prefix

    def below(self, path):
        return DiskMap(self.db, self.prefix + os.fsencode(path) + b'/')

    def __getitem__(self, key):
        row = self.db.execute('SELECT value FROM entries WHERE key=?', (self.prefix+os.fsencode(key),)).fetchone()
        if row is None:
            raise KeyError(key)
        return json.loads(row[0])

    def __setitem__(self, key, value):
        raw=self.prefix+os.fsencode(key)
        data=json.dumps(value,separators=(',', ':'),allow_nan=False)
        self._account(len(raw)+len(data))
        self.db.execute('INSERT OR REPLACE INTO entries VALUES (?,?)',(raw,data))

    def __delitem__(self, key):
        if not self.db.execute('DELETE FROM entries WHERE key=?', (self.prefix+os.fsencode(key),)).rowcount:
            raise KeyError(key)

    def _account(self,amount):
        active=_workspace.get()
        if active is not None and active.db is self.db:
            active.account(amount)

    def add(self, key):
        self.add_all((key,))

    def add_all(self, keys):
        def rows():
            for key in keys:
                raw=self.prefix+os.fsencode(key)
                self._account(len(raw)+16)
                yield (raw,)
        self.db.executemany("INSERT OR IGNORE INTO entries VALUES (?, 'null')",rows())

    def _rows(self, columns):
        order = '' if columns=='count(*)' else ' ORDER BY key'
        if self.prefix:
            return self.db.execute(f'SELECT {columns} FROM entries WHERE key>=? AND key<?'+order,
                                   (self.prefix, self.prefix[:-1]+b'0'))
        return self.db.execute(f'SELECT {columns} FROM entries'+order)

    def __len__(self):
        return self._rows('count(*)').fetchone()[0]

    def __iter__(self):
        offset = len(self.prefix)
        return (os.fsdecode(key[offset:]) for key, in self._rows('key'))

    def items(self):
        offset = len(self.prefix)
        return ((os.fsdecode(k[offset:]), json.loads(v)) for k,v in self._rows('key,value'))

    def values(self):
        return (json.loads(v) for v, in self._rows('value'))

    def __eq__(self, other):
        if not hasattr(other, 'items') or len(self)!=len(other):
            return False
        if isinstance(other,DiskMap) and self.db is other.db and self.prefix==other.prefix:
            return True
        missing = object()
        return all(other.get(key,missing)==value for key,value in self.items())


class FileTree(dict):
    """Views of a tree's directory names and verified ordinary file receipts."""

    def __init__(self, directories, files):
        super().__init__(directories=directories, files=files)


def valid_receipt(value):
    return (type(value) is dict and set(value)=={'bytes','sha256','mode'}
            and type(value['bytes']) is int and value['bytes']>=0
            and type(value['mode']) is int and not value['mode'] & ~0o700
            and type(value['sha256']) is str and len(value['sha256'])==64
            and all(c in '0123456789abcdef' for c in value['sha256']))


def records(value):
    if isinstance(value, FileTree):
        yield ['tree']
        for key in value['directories']:
            yield ['directory',key]
        for key,receipt in value['files'].items():
            yield ['file',key,receipt]
    elif isinstance(value, dict):
        yield ['object']
        for key,child in value.items():
            yield ['key',key]
            yield from records(child)
    elif isinstance(value, list):
        yield ['list']
        for child in value:
            yield from records(child)
    else:
        yield ['value',value]
        return
    yield ['end']


def write(root, manifest):
    if not has_space(root,1024**2):
        raise ArtifactError('Insufficient backup inventory space')
    digest = hashlib.sha256()
    size = 0
    with (root/FILENAME).open('xb') as output:
        os.fchmod(output.fileno(),0o600)
        for record in records(manifest):
            line = json.dumps(record, separators=(',', ':'), allow_nan=False).encode('ascii')+b'\n'
            if len(line)>RECORD_BYTES:
                raise ArtifactError('Backup inventory record is too large')
            if size//(1024**2)!=(size+len(line))//(1024**2) and not has_space(root,1024**2):
                raise ArtifactError('Insufficient backup inventory space')
            output.write(line)
            digest.update(line)
            size += len(line)
        output.flush()
        os.fsync(output.fileno())
    header = dict(format=FORMAT,id=manifest['id'],inventory=dict(bytes=size,sha256=digest.hexdigest(),mode=0o600))
    atomic_json(root/'manifest.json',header)
    return header


class IndexedManifest(dict):
    """Logical manifest accompanied by the checksummed inventory archive member."""


def invalid_number(_):
    raise ArtifactError('Nonfinite backup metadata number')


def unique_fields(items):
    result={}
    for key,value in items:
        if key in result:
            raise ArtifactError('Duplicate backup metadata key')
        result[key]=value
    return result


def read(root, header):
    if set(header)!={'format','id','inventory'} or not valid_receipt(header['inventory']):
        raise ArtifactError('Invalid backup inventory header')
    directories, files = DiskMap(), DiskMap()
    trees = 0
    digest = hashlib.sha256()
    size = 0
    with open_file(root,FILENAME) as source:
        receipt = header['inventory']
        st = os.fstat(source.fileno())
        if st.st_size!=receipt['bytes'] or st.st_mode&0o777!=0o600 or receipt['mode']!=0o600:
            raise ArtifactError('Backup inventory size or mode differs')

        def take():
            nonlocal size
            line = source.readline(RECORD_BYTES+1)
            if len(line)>RECORD_BYTES or not line.endswith(b'\n'):
                raise ArtifactError('Invalid or incomplete backup inventory record')
            size += len(line)
            digest.update(line)
            row = json.loads(line,object_pairs_hook=unique_fields,parse_constant=invalid_number)
            if type(row) is not list or not row or type(row[0]) is not str:
                raise ArtifactError('Invalid backup inventory record')
            return row

        def parse(row, depth):
            nonlocal trees
            if depth>32:
                raise ArtifactError('Invalid backup inventory nesting')
            if (len(row)==2 and row[0]=='value' and (type(row[1]) in (str,int,bool,type(None))
                    or type(row[1]) is float and math.isfinite(row[1]))):
                return row[1]
            if row==['tree']:
                trees += 1
                tree = FileTree(directories.below(str(trees)),files.below(str(trees)))
                while (child:=take())!=['end']:
                    if not (len(child)==2 and child[0]=='directory' or
                            len(child)==3 and child[0]=='file' and valid_receipt(child[2])):
                        raise ArtifactError('Invalid backup file inventory record')
                    key=child[1]
                    name(key)
                    if key in tree['directories'] or key in tree['files']:
                        raise ArtifactError('Duplicate backup inventory path')
                    if child[0]=='directory':
                        tree['directories'].add(key)
                    else:
                        tree['files'][key]=child[2]
                return tree
            if row==['object']:
                obj = {}
                while (key:=take())!=['end']:
                    if len(key)!=2 or key[0]!='key' or type(key[1]) is not str or key[1] in obj:
                        raise ArtifactError('Invalid or duplicate backup metadata key')
                    obj[key[1]]=parse(take(),depth+1)
                return obj
            if row==['list']:
                values=[]
                while (child:=take())!=['end']:
                    values.append(parse(child,depth+1))
                return values
            raise ArtifactError('Invalid backup inventory structure')

        result=parse(take(),0)
        if (source.read(1) or size!=receipt['bytes'] or digest.hexdigest()!=receipt['sha256']
                or type(result) is not dict or result.get('id')!=header['id']):
            raise ArtifactError('Backup inventory differs from its manifest')
    return IndexedManifest(result)


class JsonReader:
    """Read JSON tokens across text chunks. Control values have a bounded read size."""
    def __init__(self,chunks):
        self.chunks=iter(chunks)
        self.buffer=''
        self.decoder=json.JSONDecoder(object_pairs_hook=unique_fields,parse_constant=invalid_number)

    def peek(self):
        self.buffer=self.buffer.lstrip(' \t\r\n')
        while not self.buffer:
            part=next(self.chunks,None)
            if part is None: return ''
            self.buffer=part.lstrip(' \t\r\n')
        return self.buffer[0]

    def consume(self,token):
        if self.peek()!=token:
            raise ArtifactError('Invalid JSON punctuation')
        self.buffer=self.buffer[len(token):]

    def value(self,limit=128*1024):
        self.peek()
        while True:
            try:
                value,end=self.decoder.raw_decode(self.buffer)
            except ValueError:
                value=end=None
            if end is not None:
                if end>limit:
                    raise ArtifactError('Backup JSON field exceeds its read allowance')
                if type(value) not in (int,float) or (end<len(self.buffer) and self.buffer[end] in ',]} \r\n\t'):
                    self.buffer=self.buffer[end:]
                    return value
            chunk=next(self.chunks,None)
            if chunk is None or len(self.buffer)>limit:
                raise ArtifactError('Invalid or incomplete JSON record')
            self.buffer+=chunk

    def members(self):
        self.consume('{')
        if self.peek()!='}':
            while True:
                if self.peek()!='"': raise ArtifactError('Invalid JSON object key')
                field=self.value()
                self.consume(':')
                yield field
                if self.peek()=='}': break
                self.consume(',')
        self.consume('}')

    def elements(self):
        self.consume('[')
        if self.peek()!=']':
            while True:
                yield
                if self.peek()==']': break
                self.consume(',')
        self.consume(']')

    def skip_value(self,depth=0):
        if depth>64:
            raise ArtifactError('Invalid JSON nesting')
        token=self.peek()
        if token=='{':
            for _ in self.members(): self.skip_value(depth+1)
        elif token=='[':
            for _ in self.elements(): self.skip_value(depth+1)
        else:
            self.value(limit=2*1024**2)


def read_large_legacy(stream):
    """Stream a pre-indexed JSON manifest whose path table exceeds one metadata read."""
    directories, files = DiskMap(), DiskMap()
    serial=count()
    reader=JsonReader(iter(lambda:stream.read(32*1024),''))

    def tree():
        key=str(next(serial))
        result=FileTree(directories.below(key),files.below(key))
        fields=set()
        for field in reader.members():
            if field in fields or field not in result:
                raise ArtifactError('Invalid backup file inventory field')
            fields.add(field)
            if field=='directories':
                for _ in reader.elements():
                    path=reader.value()
                    name(path)
                    if path in result['directories'] or path in result['files']:
                        raise ArtifactError('Duplicate backup directory')
                    result['directories'].add(path)
            else:
                for path in reader.members():
                    name(path)
                    receipt=reader.value()
                    if not valid_receipt(receipt) or path in result['directories'] or path in result['files']:
                        raise ArtifactError('Invalid or duplicate backup file receipt')
                    result['files'][path]=receipt
        if fields!=set(result):
            raise ArtifactError('Incomplete backup file inventory')
        return result

    def item(depth=0):
        if depth>32: raise ArtifactError('Invalid backup metadata nesting')
        token=reader.peek()
        if token=='{':
            obj={}
            for field in reader.members():
                if field in obj: raise ArtifactError('Duplicate backup metadata key')
                is_tree=(depth==0 and field=='state_tree' or depth==2 and field=='tree')
                obj[field]=tree() if is_tree else item(depth+1)
            return obj
        if token=='[':
            return [item(depth+1) for _ in reader.elements()]
        return reader.value()

    result=item()
    if reader.peek(): raise ArtifactError('Extra backup metadata after manifest')
    return result
