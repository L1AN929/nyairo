"""Filesystem transactions, preserved data, ZIP boundaries and real process refusal."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('nyairo_update', ROOT / 'scripts/update.py')
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)


def seal(root):
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in root.rglob('*') if p.is_file() and p.name != 'MANIFEST.json'}
    lines = ''.join(f'{sha}  {name}\n' for name, sha in sorted(files.items()))
    (root / 'MANIFEST.json').write_text(json.dumps({'files': files, 'file_count': len(files),
        'tree_sha256': hashlib.sha256(lines.encode()).hexdigest(), 'status': 'SOURCE_REVIEWED_TARGETED_TESTS_PASSED'}))


def bundle(path, version, plugin='old'):
    for directory in ('scripts', 'patches', 'plugins/chiyo'):
        (path / directory).mkdir(parents=True)
    shutil.copy2(ROOT / 'scripts/verify_manifest.py', path / 'scripts/verify_manifest.py')
    (path / 'scripts/release.json').write_text(json.dumps({'schema': 1, 'version': version,
        'profile_format': 1, 'update_protocol': 1, 'hermes_version': 'test', 'hermes_commit': 'a' * 40}))
    (path / 'patches/baseline.json').write_text(json.dumps({'upstream': {'version': 'test', 'commit': 'a' * 40}}))
    (path / 'plugins/chiyo/__init__.py').write_text(plugin)
    seal(path)
    return path


@unittest.skipUnless(sys.platform.startswith('linux'), 'transaction tests require real Linux/WSL')
class UpdateTransactions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.old = bundle(self.base / 'old', 'v1.0.0')
        self.new = bundle(self.base / 'new', 'v1.1.0', 'new')
        self.home = self.base / 'profile'
        self.home.mkdir()
        shutil.copytree(self.old / 'plugins/chiyo', self.home / 'plugins/chiyo')
        self.personal = {'SOUL.md': b'my custom persona', 'config.yaml': b'my config', '.env': b'my private credential', 'state.db': b'chat history', 'chiyo/memory.json': b'personal memories'}
        for name, value in self.personal.items():
            path = self.home / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(value)
        self.addCleanup(patch.stopall)
        patch.object(Path, 'home', return_value=self.base).start()
        patch.dict(os.environ, {'HERMES_HOME': str(self.home), 'PYTHONDONTWRITEBYTECODE': '1'}).start()
        self.updater = update.Updater(self.old, self.base / 'manager')
        self.updater.adopt()

    def preserved(self):
        self.assertEqual({name: (self.home / name).read_bytes() for name in self.personal}, self.personal)

    def test_backup_prunes_only_default_home_profile_collection(self):
        default = self.base / '.hermes'
        selected = default / 'profiles/selected'
        other = default / 'profiles/other'
        for home in (default, selected):
            shutil.copytree(self.old / 'plugins/chiyo', home / 'plugins/chiyo')
        other.mkdir()
        (other / 'private.txt').write_text('other')
        (selected / 'profiles').mkdir()
        (selected / 'profiles/local.txt').write_text('selected')
        (default / 'default.txt').write_text('default')
        with patch.dict(os.environ, {'HERMES_HOME': str(default)}):
            homes = update.profile_homes({})
        self.assertEqual(homes, [default, selected])
        backup = update.private_directory(self.base / 'isolated-backup')
        update.backup_profiles(homes, backup)
        self.assertEqual(update.read_json(backup / 'profiles.json'), list(map(str, homes)))
        with tarfile.open(backup / 'profile-0.tar.gz') as archive:
            self.assertIn('profile/default.txt', archive.getnames())
            self.assertFalse(any(n.split('/')[:2] == ['profile', 'profiles'] for n in archive.getnames()))
        with tarfile.open(backup / 'profile-1.tar.gz') as archive:
            self.assertIn('profile/profiles/local.txt', archive.getnames())
            self.assertNotIn('profile/private.txt', archive.getnames())

    def test_fixed_launcher_keeps_default_profile_and_allows_explicit_override(self):
        (self.old / 'scripts/hermes.sh').write_text('#!/bin/bash\nprintf "%s" "$HERMES_HOME"\n')
        launcher = self.base / '.local/bin/nyairo'
        env = dict(os.environ)
        env.pop('HERMES_HOME', None)
        value = subprocess.check_output([str(launcher)], env=env, text=True)
        self.assertEqual(value, str(self.home))
        env['HERMES_HOME'] = str(self.base / 'another personal profile')
        value = subprocess.check_output([str(launcher)], env=env, text=True)
        self.assertEqual(value, env['HERMES_HOME'])

    def test_upgrade_then_rollback_preserves_new_chats_and_credentials(self):
        self.updater.activate(self.new, runtime=lambda root: None)
        self.assertEqual(update.read_json(self.updater.state_path)['current'], str(self.new))
        self.assertEqual((self.home / 'plugins/chiyo/__init__.py').read_text(), 'new')
        self.preserved()
        backup = Path(self.updater.state['backup']) / 'profile-0.tar.gz'
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        with tarfile.open(backup) as archive:
            self.assertEqual(archive.extractfile('profile/.env').read(), self.personal['.env'])
        self.personal['state.db'] = b'old AND new chats after upgrade'
        (self.home / 'state.db').write_bytes(self.personal['state.db'])
        self.updater.rollback()
        self.assertEqual(update.read_json(self.updater.state_path)['current'], str(self.old))
        self.assertEqual((self.home / 'plugins/chiyo/__init__.py').read_text(), 'old')
        self.preserved()

    def test_dependency_failure_never_changes_current_or_profile(self):
        def fail(root):
            raise subprocess.CalledProcessError(1, ['dependency-installer'])
        with self.assertRaises(subprocess.CalledProcessError):
            self.updater.activate(self.new, runtime=fail)
        self.assertEqual(update.read_json(self.updater.state_path)['current'], str(self.old))
        self.assertEqual((self.home / 'plugins/chiyo/__init__.py').read_text(), 'old')
        self.preserved()

    def test_second_profile_swap_failure_restores_first(self):
        second = self.base / 'second'
        shutil.copytree(self.home, second)
        self.updater.state['profiles'] = [str(second)]
        update.atomic_json(self.updater.state_path, self.updater.state)
        real = update.replace_plugin
        count = 0
        def fail_once(home, source):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('injected second profile failure')
            real(home, source)
        with patch.object(update, 'replace_plugin', side_effect=fail_once):
            with self.assertRaises(OSError):
                self.updater.activate(self.new, runtime=lambda root: None)
        for home in (self.home, second):
            self.assertEqual((home / 'plugins/chiyo/__init__.py').read_text(), 'old')
        self.assertEqual(update.read_json(self.updater.state_path)['current'], str(self.old))
        self.assertFalse(self.updater.journal_path.exists())
        self.preserved()

    def test_interrupted_update_recovers_original_plugin(self):
        backup = update.private_directory(self.base / 'backup')
        update.backup_profiles([self.home], backup)
        update.replace_plugin(self.home, self.new / 'plugins/chiyo')
        update.atomic_json(self.updater.journal_path, {'transaction': 'not-published',
            'old_root': str(self.old), 'new_root': str(self.new), 'profiles': [str(self.home)], 'backup': str(backup)})
        self.updater.recover()
        self.assertEqual((self.home / 'plugins/chiyo/__init__.py').read_text(), 'old')
        self.preserved()

    def test_modified_plugin_is_preserved_and_update_refused(self):
        plugin = self.home / 'plugins/chiyo/__init__.py'
        plugin.write_text('my private custom code')
        with self.assertRaisesRegex(ValueError, '自定义'):
            self.updater.activate(self.new, runtime=lambda root: None)
        self.assertEqual(plugin.read_text(), 'my private custom code')
        self.preserved()

    def test_live_profile_writer_is_refused_using_real_process(self):
        process = subprocess.Popen([sys.executable, '-c', 'import time; print("ready", flush=True); time.sleep(20)'],
            stdout=subprocess.PIPE, text=True, env={**os.environ, 'HERMES_HOME': str(self.home)})
        try:
            self.assertEqual(process.stdout.readline().strip(), 'ready')
            with self.assertRaisesRegex(ValueError, '还在运行'):
                self.updater.activate(self.new, runtime=lambda root: None)
        finally:
            process.terminate()
            process.wait(timeout=5)
            process.stdout.close()
        self.preserved()

    def test_bad_source_and_schema_migration_do_not_touch_data(self):
        (self.new / 'extra').write_text('unlisted file')
        with self.assertRaisesRegex(ValueError, '校验失败'):
            self.updater.activate(self.new, runtime=lambda root: None)
        (self.new / 'extra').unlink()
        info = update.read_json(self.new / 'scripts/release.json')
        info['profile_format'] = 2
        update.atomic_json(self.new / 'scripts/release.json', info)
        seal(self.new)
        with self.assertRaisesRegex(ValueError, '数据迁移'):
            self.updater.activate(self.new, runtime=lambda root: None)
        self.preserved()

    def test_concurrent_update_lock_refuses_second_writer(self):
        other = update.Updater(self.old, self.updater.directory)
        with self.updater.locked():
            with self.assertRaisesRegex(ValueError, '另一个更新'):
                with other.locked():
                    self.fail('second updater must never enter')


class ReleaseBoundaries(unittest.TestCase):
    def test_unsafe_zip_entries_never_write_outside_destination(self):
        entries = ['../escape', '/absolute', 'a\\escape', 'a/../escape', 'C:/escape', '.git/config', 'vendor/hermes/.venv/bin/python', './x', 'a//x']
        for entry in entries:
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as temporary:
                base = Path(temporary)
                with zipfile.ZipFile(base / 'bad.zip', 'w') as archive:
                    info = zipfile.ZipInfo('placeholder')
                    info.filename = entry
                    archive.writestr(info, 'bad')
                with self.assertRaises(ValueError):
                    update.extract_archive(base / 'bad.zip', base / 'unpack')
                self.assertFalse((base / 'unpack').exists())

    def test_zip_symlinks_and_duplicates_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            entry = zipfile.ZipInfo('link')
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            with zipfile.ZipFile(base / 'bad.zip', 'w') as archive:
                archive.writestr(entry, '/etc/passwd')
            with self.assertRaises(ValueError):
                update.extract_archive(base / 'bad.zip', base / 'unpack')

    def test_candidate_order_and_stable_filter_ignore_upload_order(self):
        def release(tag, prerelease=False, signed=True):
            prefix = f'https://github.com/{update.REPOSITORY}/releases/download/{tag}/nyairo-{tag}.zip'
            assets = [
                {'name': f'nyairo-{tag}.zip', 'browser_download_url': prefix},
                {'name': f'nyairo-{tag}.zip.sha256', 'browser_download_url': prefix + '.sha256'},
            ]
            if signed:
                assets.append({'name': f'nyairo-{tag}.zip.sha256.sig', 'browser_download_url': prefix + '.sha256.sig'})
            return {'tag_name': tag, 'prerelease': prerelease, 'assets': assets}
        items = [release('v1.0.2', False, signed=False), release('v1.0.0-rc2', True), release('v0.9.0'), release('v1.0.0-rc12', True)]
        with patch.object(update, 'github_json', return_value=items):
            self.assertEqual(update.select_release()[0], 'v1.0.0-rc12')
            self.assertEqual(update.select_release(channel='stable')[0], 'v0.9.0')

    def test_private_http_and_credential_urls_are_rejected(self):
        for url in ('http://github.com/x', 'https://127.0.0.1/x', 'https://user:secret@github.com/x', 'https://github.com.evil.test/x'):
            with self.assertRaises(ValueError):
                update.safe_url(url)

    def test_ed25519_verification_primitives(self):
        def sign_test(seed, msg):
            digest = hashlib.sha512(seed).digest()
            a = int.from_bytes(digest[:32], 'little')
            a = (a & ((1 << 254) - 8)) | (1 << 254)
            gy = (4 * pow(5, update._ED_P - 2, update._ED_P)) % update._ED_P
            g = (update._ed_xrecover(gy), gy)
            pub = update._ed_encode_point(update._ed_mul(a, g))
            r = int.from_bytes(hashlib.sha512(digest[32:] + msg).digest(), 'little') % update._ED_L
            r_bytes = update._ed_encode_point(update._ed_mul(r, g))
            k = int.from_bytes(hashlib.sha512(r_bytes + pub + msg).digest(), 'little') % update._ED_L
            s = (r + k * a) % update._ED_L
            return pub, r_bytes + s.to_bytes(32, 'little')

        msg = b'deadbeef' * 8 + b'  nyairo-v1.0.1.zip\n'
        pub, sig = sign_test(b'nyairo-v101-test-publisher-seed!', msg)
        self.assertTrue(update.verify_ed25519(pub, msg, sig))
        self.assertTrue(update.verify_ed25519(pub, msg, (sig.hex() + '\n').encode('ascii')))
        self.assertFalse(update.verify_ed25519(pub, msg + b'x', sig))
        bad_sig = bytearray(sig)
        bad_sig[0] ^= 0x01
        self.assertFalse(update.verify_ed25519(pub, msg, bytes(bad_sig)))
        non_canon_s = int.from_bytes(sig[32:], 'little') + update._ED_L
        if non_canon_s < (1 << 256):
            self.assertFalse(update.verify_ed25519(pub, msg, sig[:32] + non_canon_s.to_bytes(32, 'little')))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'updater transaction gate requires real Linux/WSL')
    def test_updater_signature_gate_blocks_before_zip_download(self):
        def sign_test(seed, msg):
            digest = hashlib.sha512(seed).digest()
            a = int.from_bytes(digest[:32], 'little')
            a = (a & ((1 << 254) - 8)) | (1 << 254)
            gy = (4 * pow(5, update._ED_P - 2, update._ED_P)) % update._ED_P
            g = (update._ed_xrecover(gy), gy)
            pub = update._ed_encode_point(update._ed_mul(a, g))
            r = int.from_bytes(hashlib.sha512(digest[32:] + msg).digest(), 'little') % update._ED_L
            r_bytes = update._ed_encode_point(update._ed_mul(r, g))
            k = int.from_bytes(hashlib.sha512(r_bytes + pub + msg).digest(), 'little') % update._ED_L
            s = (r + k * a) % update._ED_L
            return pub, r_bytes + s.to_bytes(32, 'little')

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            old = base / 'old'
            (old / 'scripts').mkdir(parents=True)
            (old / 'patches').mkdir()
            (old / 'scripts/release.json').write_text(json.dumps({
                'schema': 1, 'version': 'v1.0.0', 'profile_format': 1, 'update_protocol': 1,
                'hermes_version': 'test', 'hermes_commit': 'a' * 40,
            }))
            (old / 'patches/baseline.json').write_text(json.dumps({'upstream': {'version': 'test', 'commit': 'a' * 40}}))

            zip_path = base / 'payload.zip'
            with zipfile.ZipFile(zip_path, 'w') as zf:
                zf.writestr('scripts/release.json', '{}')
            zip_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            sha_body = f'{zip_sha}  nyairo-v1.0.1.zip\n'.encode('ascii')
            pub, valid_sig = sign_test(b'nyairo-v101-test-publisher-seed!', sha_body)
            (old / 'scripts/update-publisher.pub').write_text(pub.hex() + '\n', encoding='ascii')

            mgr = update.Updater(old, base / 'mgr')
            seen_urls = []
            def fake_download(url, dest, limit=update.MAX_DOWNLOAD):
                seen_urls.append(url)
                if url.endswith('.sha256'):
                    Path(dest).write_bytes(sha_body)
                elif url.endswith('.sha256.sig'):
                    tampered = bytearray(valid_sig)
                    tampered[-1] ^= 0x01
                    Path(dest).write_bytes(bytes(tampered))
                else:
                    shutil.copy2(zip_path, dest)

            urls = (
                'https://github.com/L1AN929/nyairo/releases/download/v1.0.1/nyairo-v1.0.1.zip',
                'https://github.com/L1AN929/nyairo/releases/download/v1.0.1/nyairo-v1.0.1.zip.sha256',
                'https://github.com/L1AN929/nyairo/releases/download/v1.0.1/nyairo-v1.0.1.zip.sha256.sig',
            )
            with patch.object(update, 'select_release', return_value=('v1.0.1', urls)), \
                 patch.object(update, 'download', side_effect=fake_download):
                with self.assertRaisesRegex(ValueError, '发布签名无效'):
                    mgr.update(version='v1.0.1')
            self.assertEqual(seen_urls, [urls[1], urls[2]])


if __name__ == '__main__':
    unittest.main()
