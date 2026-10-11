"""Small synthetic safety fixtures; never inspect a user's cache."""
import json
import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from test_build_steward import build_steward as engine, audit_args, temporary_directory, AVAILABLE, reserve_args


class CacheSafetyTests(unittest.TestCase):
    def fixture(self, parent):
        root = parent / 'go-cache'
        root.mkdir()
        shard = root / 'ab'
        shard.mkdir()
        (root / 'README').write_text('synthetic compilation cache')
        (shard / ('ab' + '1' * 62 + '-d')).write_bytes(b'synthetic compiled data')
        args = audit_args(root=root)
        args.go_cache_root = [str(root)]
        args.min_age_hours = 0  # disposable fixture only
        with mock.patch.object(engine, 'process_state', return_value=AVAILABLE):
            plan = engine.build_plan(args)
        return root, shard, args, plan

    def action(self, parent, plan):
        item = next(x for x in plan['candidates'] if x['kind'] == 'go-build-cache-shard')
        planpath = parent / 'plan.json'
        engine.atomic_create_json(planpath, plan)
        return SimpleNamespace(plan=str(planpath), item=[item['id']],
            approve=engine.approval_digest(plan['plan_digest'], [item]),
            receipt=str(parent / 'receipt.json'), state_dir=str(parent / 'state'), receipt_reserve_mib=0)

    def test_real_recognition_and_apply_preserves_metadata_and_unselected_shard(self):
        with temporary_directory() as d:
            parent = Path(d); root, shard, _, plan = self.fixture(parent)
            other = root / 'cd'; other.mkdir()
            (other / ('cd' + '2'*62 + '-a')).write_bytes(b'keep')
            args = self.action(parent, plan)
            with mock.patch.object(engine, 'process_state', return_value=AVAILABLE), mock.patch.object(engine, 'check_open_handles', return_value='clear'):
                receipt = engine.apply_plan(args)
            self.assertFalse(shard.exists()); self.assertTrue(other.exists()); self.assertTrue((root/'README').exists())
            self.assertEqual(receipt['status'], 'complete')
            self.assertEqual(receipt['effects'][0]['status'], 'reclaimed')

    def test_mixed_tree_source_fuzz_or_module_data_is_protected(self):
        for name in ['source.go', 'fuzz', 'mod', '.git']:
            with self.subTest(name=name), temporary_directory() as d:
                root, shard, args, _ = self.fixture(Path(d))
                (root / name).mkdir()
                with mock.patch.object(engine, 'process_state', return_value=AVAILABLE):
                    plan = engine.build_plan(args)
                self.assertTrue(all(x['classification'] != 'eligible' for x in plan['candidates']))

    def test_invalid_hash_prefix_symlink_hardlink_and_nested_tree_refused(self):
        for variant in ['prefix', 'symlink', 'hardlink', 'nested']:
            with self.subTest(variant=variant), temporary_directory() as d:
                root, shard, _, _ = self.fixture(Path(d))
                payload = next(shard.iterdir())
                if variant == 'prefix': payload.rename(shard/('cd'+'1'*62+'-d'))
                if variant == 'symlink': (shard/('ab'+'2'*62+'-d')).symlink_to(payload)
                if variant == 'hardlink': os.link(payload, root.parent/'external')
                if variant == 'nested': (shard/'nested').mkdir()
                self.assertFalse(engine.go_cache_shard_valid(str(shard), str(root)))

    def test_active_go_producer_blocks_audit_and_apply(self):
        with temporary_directory() as d:
            parent=Path(d); _, shard, audit, plan=self.fixture(parent)
            running={'status':'available','known_producers_running':['go']}
            with mock.patch.object(engine,'process_state',return_value=running):
                active=engine.build_plan(audit)
                self.assertEqual(next(x for x in active['candidates'] if x['kind']=='go-build-cache-shard')['classification'],'active')
                with self.assertRaises(engine.StewardError): engine.apply_plan(self.action(parent,plan))
            self.assertTrue(shard.exists())

    def test_go_command_basename_detected_from_process_table(self):
        process=SimpleNamespace(returncode=0,stderr='',stdout='/opt/go/bin/go\n/usr/bin/swiftc\n')
        with mock.patch.object(engine.subprocess,'run',return_value=process):
            self.assertIn('go',engine.process_state()['known_producers_running'])

    def test_new_reservation_after_audit_blocks_apply(self):
        for outcome in [None,'interrupted']:
            with self.subTest(outcome=outcome), temporary_directory() as d:
                parent=Path(d); root,shard,_,plan=self.fixture(parent); args=self.action(parent,plan)
                reserve=reserve_args(parent,Path(args.state_dir),peak=1,floor=0);reserve.cache_root=[str(root)]
                with mock.patch.object(engine,'process_state',return_value=AVAILABLE), mock.patch.object(engine,'free_bytes_for',return_value=100*1024**3), mock.patch.object(engine,'check_open_handles',return_value='clear'):
                    lease=engine.lease_start(reserve)
                    if outcome: engine.lease_transition(SimpleNamespace(state_dir=args.state_dir,lease=lease['lease_id'],outcome=outcome),'closed')
                    with self.assertRaises(engine.StewardError): engine.apply_plan(args)
                self.assertTrue(shard.exists())

    def test_explicit_protection_and_overlap_survives_apply(self):
        with temporary_directory() as d:
            parent=Path(d);root,shard,audit,_=self.fixture(parent);audit.protect_root=[str(root)]
            with mock.patch.object(engine,'process_state',return_value=AVAILABLE):plan=engine.build_plan(audit)
            self.assertEqual(next(x for x in plan['candidates'] if x['kind']=='go-build-cache-shard')['classification'],'protected')
            with self.assertRaises(engine.StewardError):engine.select_eligible(plan,[plan['candidates'][0]['id']])
            self.assertTrue(shard.exists())

    def test_changed_layout_after_prepare_blocks_without_deletion(self):
        with temporary_directory() as d:
            parent=Path(d);root,shard,_,plan=self.fixture(parent);args=self.action(parent,plan)
            (root/'source.go').write_bytes(b'authoritative')
            with self.assertRaises(engine.StewardError):engine.apply_plan(args)
            self.assertTrue(shard.exists());self.assertFalse(Path(args.receipt).exists())

    def test_open_or_unavailable_handles_fail_closed(self):
        for handles in ['open','unavailable']:
            with self.subTest(handles=handles),temporary_directory() as d:
                parent=Path(d);_,shard,_,plan=self.fixture(parent);args=self.action(parent,plan)
                with mock.patch.object(engine,'process_state',return_value=AVAILABLE),mock.patch.object(engine,'check_open_handles',return_value=handles):
                    with self.assertRaises(engine.StewardError):engine.apply_plan(args)
                self.assertTrue(shard.exists())

    def test_scope_limits_and_discovery_cap(self):
        with temporary_directory() as d:
            _,_,args,plan=self.fixture(Path(d));item=plan['candidates'][0]
            large=json.loads(json.dumps(plan));large['candidates'][0]['snapshot']['allocated_bytes']=11*1024**3
            with self.assertRaises(engine.StewardError):engine.select_eligible(large,[item['id']])
            args.max_candidates=1
            with mock.patch.object(engine,'process_state',return_value=AVAILABLE):partial=engine.build_plan(args)
            self.assertEqual(partial['audit']['status'],'partial')

    def test_read_only_go_audit_writes_nothing(self):
        with temporary_directory() as d:
            root,shard,args,_=self.fixture(Path(d));args.read_only=True;args.output=None
            before=sorted(str(p) for p in root.rglob('*'))
            with mock.patch.object(engine,'process_state',return_value=AVAILABLE),mock.patch.object(engine,'atomic_create_json',side_effect=AssertionError('write')):
                engine.command_audit(args)
            self.assertEqual(before,sorted(str(p) for p in root.rglob('*')))

    def test_control_output_parent_symlink_cannot_redirect_private_files(self):
        with temporary_directory() as d:
            parent=Path(d);target=parent/'outside';target.mkdir();link=parent/'redirect';link.symlink_to(target,target_is_directory=True)
            for writer in [engine.atomic_create_json,engine.atomic_create_text]:
                with self.assertRaises(engine.StewardError):writer(link/'review',{} if writer==engine.atomic_create_json else 'private')
            self.assertEqual(list(target.iterdir()),[])

    def test_new_cli_option_runs_without_generic_root(self):
        with temporary_directory() as d:
            root,_,_,_=self.fixture(Path(d))
            args=engine.build_parser().parse_args(['audit','--go-cache-root',str(root),'--read-only','--min-size-mib','0'])
            with mock.patch.object(engine,'process_state',return_value=AVAILABLE):self.assertEqual(engine.command_audit(args),0)
