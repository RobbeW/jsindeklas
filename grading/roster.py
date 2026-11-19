"""Roster helpers: LMS zip import and display names for the private manifest.

The school LMS exports hand-ins as ``<opdracht>/<KLAS>/<Achternaam Voornaam>/<bestand>.pdf``.
The folder name is the authoritative roster spelling; the cover page holds what the pupil
typed. Intake still compares the manifest ``name``/``class_name`` with the cover, so those
fields keep the cover spelling, while ``display_name``/``display_class`` feed the reports.
"""
import json
import re
import shutil
import stat
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

from grading.common import read_json, write_json


def _tokens(text):
    plain = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode().lower()
    return re.findall(r'[a-z]+', plain)


def slug(text):
    return '-'.join(_tokens(text))


def display_name(cover_name, folder_name):
    """Pupil's own spelling (accents, word order) with roster capitalisation where it is missing.

    Returns None when cover and roster name differ, so the caller can keep a reviewed value.
    """
    if not cover_name or sorted(_tokens(cover_name)) != sorted(_tokens(folder_name)):
        return None
    folder = {tuple(_tokens(w)): w for w in folder_name.split()}
    words = []
    for word in cover_name.split():
        if word[:1].isupper():
            words.append(word)
        else:
            words.append(folder.get(tuple(_tokens(word))) or word[:1].upper() + word[1:])
    return ' '.join(words)


def name_match(cover_name, folder_name):
    cover, folder = set(_tokens(cover_name)), set(_tokens(folder_name))
    if cover == folder:
        return 'match'
    return 'partial' if cover & folder else 'mismatch'


def _cover_identity(pdf_path):
    from pypdf import PdfReader
    text = PdfReader(str(pdf_path)).pages[0].extract_text() or ''
    name = re.search(r'^Naam:\s*(.*?)\s*$', text, re.M)
    klass = re.search(r'^Klas:\s*(.*?)\s*$', text, re.M)
    return (name.group(1) if name else None), (klass.group(1) if klass else None)


def import_lms(workspace, zip_path, class_id, batch, assessment_id='toets_3', attempt_slot='eerste'):
    """Extract one class from an LMS zip into submissions/<batch>/ and extend the manifest.

    Returns report rows. Existing manifest entries for the same class are refused, source
    files are written read-only, and the manifest is backed up before it changes.
    """
    workspace = Path(workspace)
    submissions = workspace / 'submissions'
    target = submissions / batch
    if target.exists():
        raise ValueError(f'Map {target} bestaat al; kies een andere batchnaam.')
    manifest_path = workspace / 'intake' / 'manifest.json'
    manifest = read_json(manifest_path) if manifest_path.exists() else {'entries': []}
    if any(e.get('class_id') == class_id and e.get('assessment_id') == assessment_id for e in manifest['entries']):
        raise ValueError(f'Het manifest bevat al inzendingen van {class_id} voor {assessment_id}.')
    with zipfile.ZipFile(zip_path) as archive:
        pdfs = []
        for info in archive.infolist():
            parts = PurePosixPath(info.filename).parts
            if info.is_dir() or not info.filename.lower().endswith('.pdf') or len(parts) < 3:
                continue
            if '..' in parts or parts[0].startswith('/'):
                raise ValueError('Onveilig pad in zip.')
            if parts[-3].upper() != class_id.upper():
                continue
            pdfs.append((info, parts))
        if not pdfs:
            raise ValueError(f'Geen pdf\'s voor klas {class_id} gevonden in de zip.')
        folders = {}
        for info, parts in pdfs:
            folders.setdefault(parts[-2], []).append((info, parts))
        target.mkdir(parents=True, mode=0o700)
        rows, entries = [], []
        for folder, items in sorted(folders.items()):
            if len(items) != 1:
                rows.append({'folder': folder, 'status': 'meerdere-pdfs', 'source': None})
                continue
            info, parts = items[0]
            destination = target / folder / parts[-1]
            destination.parent.mkdir(mode=0o700)
            with archive.open(info) as source, open(destination, 'xb') as out:
                shutil.copyfileobj(source, out)
            destination.chmod(stat.S_IRUSR | stat.S_IRGRP)
            cover_name, cover_class = _cover_identity(destination)
            match = name_match(cover_name, folder)
            relative = destination.relative_to(submissions).as_posix()
            rows.append({'folder': folder, 'status': match, 'source': relative,
                         'cover_name': cover_name, 'cover_class': cover_class})
            if match != 'match' or not cover_class:
                continue
            entries.append({'roster_id': f'{class_id.lower()}-{slug(folder)}', 'class_id': class_id,
                            'name': cover_name, 'class_name': cover_class,
                            'display_name': display_name(cover_name, folder) or folder,
                            'display_class': class_id, 'assessment_id': assessment_id,
                            'attempt_slot': attempt_slot, 'source': relative})
    if manifest_path.exists():
        backup = manifest_path.with_name(f'manifest.before-{batch}.json')
        if not backup.exists():
            shutil.copy2(manifest_path, backup)
    manifest['entries'].extend(entries)
    write_json(manifest_path, manifest)
    return rows


def add_display_names(workspace):
    """Fill display_name/display_class for existing entries from their LMS folder names."""
    manifest_path = Path(workspace) / 'intake' / 'manifest.json'
    manifest = read_json(manifest_path)
    changed = 0
    for entry in manifest['entries']:
        folder = PurePosixPath(entry['source']).parent.name
        name = display_name(entry['name'], folder)
        updates = {'display_class': entry['class_id']}
        if name:
            updates['display_name'] = name
        if any(entry.get(k) != v for k, v in updates.items()):
            entry.update(updates)
            changed += 1
    if changed:
        write_json(manifest_path, manifest)
    return changed
