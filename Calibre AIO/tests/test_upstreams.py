import importlib.util
import io
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('aio_upstreams', ROOT / 'scripts/upstreams.py')
upstreams = importlib.util.module_from_spec(spec)
spec.loader.exec_module(upstreams)


class UpstreamUpdateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ('upstream.json', 'build.yaml', 'config.yaml', 'CHANGELOG.md', 'README.md', 'NOTICE.md'):
            (self.root / name).write_bytes((ROOT / name).read_bytes())
        self.root_patch = patch.object(upstreams, 'ROOT', self.root)
        self.root_patch.start()
        self.before = {p.name: p.read_bytes() for p in self.root.iterdir()}

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_update_regenerates_both_pins_build_and_revision(self):
        data = upstreams.load_manifest()
        def latest(name, known=None):
            return dict(data[name], version='v9.0.0', commit='f' * 40, sha256='e' * 64)
        with (patch.object(upstreams, 'latest', latest), patch.object(upstreams, 'check_chromium'),
              patch.object(sys, 'argv', ['upstreams', 'update'])):
            upstreams.main()
        updated = upstreams.load_manifest()
        self.assertEqual(updated['cwa']['version'], 'v9.0.0')
        self.assertEqual(updated['shelfmark']['version'], 'v9.0.0')
        previous = upstreams.app_version(self.before['config.yaml'].decode())
        expected = upstreams.next_version(previous)
        self.assertNotEqual(expected, previous)
        config = (self.root / 'config.yaml').read_text()
        self.assertIn(f'version: "{expected}"', config)
        self.assertIn('description: "CWA v9.0.0 and Shelfmark v9.0.0 - ', config)
        self.assertIn('/badge/CWA-v9.0.0-', (self.root / 'README.md').read_text())
        self.assertIn('- Version currently packaged: v9.0.0', (self.root / 'NOTICE.md').read_text())
        self.assertEqual((self.root / 'build.yaml').read_text(), upstreams.render(updated))

    def test_chromium_pin_must_match_shelfmark(self):
        pins = 'ARG CHROMIUM_VERSION=1\nARG CHROMIUM_SNAPSHOT=2\n'
        (self.root / 'Dockerfile').write_text(pins)
        def serve(text):
            return patch.object(upstreams, 'request', return_value=io.BytesIO(text.encode()))
        for text in (pins, 'FROM debian\n'):
            with self.subTest(text=text), serve(text):
                upstreams.check_chromium('f' * 40)
        for text in (pins.replace('=1', '=3'), 'ARG CHROMIUM_VERSION=1\n'):
            with self.subTest(text=text), serve(text), self.assertRaises(ValueError):
                upstreams.check_chromium('f' * 40)

    def test_pinned_versions_reproduce_a_proposal(self):
        data = upstreams.load_manifest()
        def release(name, tag, known=None):
            return dict(data[name], version=tag, commit='f' * 40, sha256='e' * 64)
        argv = ['upstreams', 'update', '--cwa-version', 'v9.0.0',
                '--shelfmark-version', data['shelfmark']['version']]
        with (patch.object(upstreams, 'release', release), patch.object(sys, 'argv', argv),
              self.assertRaisesRegex(ValueError, 'provenance')):
            upstreams.main()
        with (patch.object(upstreams, 'release', lambda name, tag, known=None: dict(data[name], version=tag)
                           if tag != data[name]['version'] else data[name]),
              patch.object(sys, 'argv', argv)):
            upstreams.main()
        updated = upstreams.load_manifest()
        self.assertEqual(updated['cwa']['version'], 'v9.0.0')
        self.assertEqual(updated['shelfmark'], data['shelfmark'])
        version = re.search(r'^version: "(.+)"$', (self.root / 'config.yaml').read_text(), re.M)[1]
        self.assertTrue((self.root / 'CHANGELOG.md').read_text().startswith(
            f'# Changelog\n\n## {version}\n\n### Changed\n\n- Update CWA to v9.0.0.\n\n'))

    def test_unchanged_release_provenance_must_match_without_file_changes(self):
        data = upstreams.load_manifest()
        with (patch.object(upstreams, 'latest', lambda name, known=None: dict(data[name], sha256='e' * 64)),
              patch.object(sys, 'argv', ['upstreams', 'update']), self.assertRaises(ValueError)):
            upstreams.main()
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, self.before)

    def test_unchanged_pin_skips_the_archive_download(self):
        known = upstreams.load_manifest()['cwa']
        answers = [io.BytesIO(json.dumps([{'tag_name': known['version']}]).encode()),
                   io.BytesIO(json.dumps({'tag_name': known['version']}).encode()),
                   io.BytesIO(json.dumps({'sha': known['commit']}).encode())]
        with patch.object(upstreams, 'request', side_effect=answers) as request:
            self.assertEqual(upstreams.latest('cwa', known), known)
        self.assertEqual(request.call_count, 3)

    @staticmethod
    def github(cwa, shelfmark='v99.0.0'):
        """Serve these releases (CWA: newest first), any commit and any archive."""
        def request(url, github=False):
            if url.endswith('.tar.gz'):
                return io.BytesIO(b'archive')
            if '/commits/' in url:
                return io.BytesIO(json.dumps({'sha': 'f' * 40}).encode())
            if '/releases?' in url:
                return io.BytesIO(json.dumps([{'tag_name': tag, 'prerelease': '-' in tag} for tag in cwa]).encode())
            tag = url.rsplit('/', 1)[1]
            return io.BytesIO(json.dumps({'tag_name': shelfmark if tag == 'latest' else tag}).encode())
        return patch.object(upstreams, 'request', side_effect=request)

    def test_new_cwa_major_waits_for_an_explicit_version(self):
        known = dict(upstreams.load_manifest()['cwa'], version='v4.0.8', commit='f' * 40)
        with self.github(['v5.0.0', 'v4.0.8']):
            self.assertEqual(upstreams.latest('cwa', known), known)
            self.assertEqual(upstreams.release('cwa', 'v5.0.0', known)['version'], 'v5.0.0')

    def test_updates_of_the_pinned_cwa_major_continue_beside_other_majors(self):
        known = dict(upstreams.load_manifest()['cwa'], commit='f' * 40)
        for pinned, releases, expected in (
                ('v4.0.8', ['v5.0.0', 'v4.0.10', 'v4.0.9', 'v4.0.8'], 'v4.0.10'),
                ('v4.0.8', ['v4.1.0-rc1', 'v4.0.9'], 'v4.0.9'),
                ('v5.0.0', ['v4.0.9', 'v5.0.0'], 'v5.0.0'),
                ('v5.0.0', ['v4.0.9', 'v5.0.1', 'v5.0.0'], 'v5.0.1')):
            with self.subTest(pinned=pinned, releases=releases), self.github(releases):
                self.assertEqual(upstreams.latest('cwa', dict(known, version=pinned))['version'], expected)

    def test_new_cwa_major_does_not_block_shelfmark_updates(self):
        data = upstreams.load_manifest()
        data['cwa']['commit'] = 'f' * 40
        (self.root / 'upstream.json').write_text(json.dumps(data))
        with (self.github(['v99.0.0']), patch.object(upstreams, 'check_chromium'),
              patch.object(sys, 'argv', ['upstreams', 'update'])):
            upstreams.main()
        updated = upstreams.load_manifest()
        self.assertEqual(updated['cwa'], data['cwa'])
        self.assertEqual(updated['shelfmark']['version'], 'v99.0.0')

    def test_downgrade_is_rejected_without_file_changes(self):
        data = upstreams.load_manifest()
        with (patch.object(upstreams, 'latest', lambda name, known=None: dict(data[name], version='v0.0.1')),
              patch.object(sys, 'argv', ['upstreams', 'update']), self.assertRaises(ValueError)):
            upstreams.main()
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, self.before)

    def test_manifest_repository_cannot_redirect_update_source(self):
        data = upstreams.load_manifest()
        data['shelfmark']['repository'] = 'untrusted/other'
        (self.root / 'upstream.json').write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            upstreams.load_manifest()
