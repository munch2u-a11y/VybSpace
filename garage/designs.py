"""Shared visual proposals. The workspace picker determines the only writable path."""
import fcntl
import hashlib
import json
import os
import stat
import uuid


def validate(book):
    if not (isinstance(book, dict) and isinstance(book.get('versions'), list)
            and isinstance(book.get('selection'), dict)):
        raise ValueError('Invalid workspace design file.')
    for item in book['versions']:
        if not (isinstance(item, dict) and isinstance(item.get('name'), str)
                and isinstance(item.get('parts'), dict) and isinstance(item.get('links'), list)):
            raise ValueError('Invalid design in the workspace.')
    if any(type(i) is not int or not 0 <= i < len(book['versions']) for i in book['selection'].values()):
        raise ValueError('Invalid saved design selection.')


def designs(root, request):
    folder = root / '.vybspace'
    filename = 'designs.json'
    empty = {'versions': [], 'selection': {}}
    if 'book' in request:
        validate(request['book'])
        folder.mkdir(mode=0o700, exist_ok=True)
    try:
        directory = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {'revision': '', 'book': empty}
    try:
        # Serialize the revision check and replace even across separate garage processes.
        fcntl.flock(directory, fcntl.LOCK_EX)
        try:
            fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            revision, book = '', empty
        else:
            with os.fdopen(fd, 'rb') as stream:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise ValueError('Expected a regular workspace design file.')
                raw = stream.read()
            revision = hashlib.sha256(raw).hexdigest()
            if request.get('since') == revision and 'book' not in request:
                return {}
            book = json.loads(raw)
            validate(book)
        if 'book' not in request or request.get('revision') != revision:
            return {'revision': revision, 'book': book}
        raw = (json.dumps(request['book'], ensure_ascii=False, allow_nan=False, indent=2)+'\n').encode()
        tmp = '.'+uuid.uuid4().hex+'.tmp'
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(fd)
            os.replace(tmp, filename, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            os.unlink(tmp, dir_fd=directory)
            raise
        return {'revision': hashlib.sha256(raw).hexdigest()}
    finally:
        os.close(directory)
