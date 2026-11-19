"""Fixtures Sync qua Argo; không AWS, network, Secret data hoặc cluster thật."""

import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml


ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('sync_bootstrap_fixture', ROOT/'infrastructure/kubernetes/ansible/scripts/manage_eso_bootstrap.py')
boot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot)
spec = importlib.util.spec_from_file_location('manage_eso_sync_fixture', ROOT/'infrastructure/kubernetes/ansible/scripts/manage_eso_sync.py')
sync = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'manage_eso_bootstrap': boot}):
    spec.loader.exec_module(sync)
BOOT_SHA, SYNC_SHA, REV = 'a'*64, 'b'*64, 'c'*40


def fixture():
    docs = [yaml.safe_load((ROOT/name).read_text()) for name in boot.BOOTSTRAP_FILES]
    project = next(x for x in docs if x['kind']=='AppProject' and x['metadata']['name']=='nt548-platform-external-secrets')
    chart = [{'group': x['group'], 'kind': x['kind'], 'namespace':'', 'name':x['name']} for x in project['spec']['clusterResourceWhitelist']]
    for kind, group, names in (
        ('Deployment','apps', ['nt548-eso-dev','nt548-eso-dev-webhook','nt548-eso-dev-cert-controller']),
        ('ServiceAccount','', ['nt548-eso-dev','nt548-eso-dev-webhook','nt548-eso-dev-cert-controller']),
        ('Role','rbac.authorization.k8s.io', ['fixture-role-1','fixture-role-2','fixture-role-3','fixture-role-4']),
        ('RoleBinding','rbac.authorization.k8s.io', ['fixture-binding-1','fixture-binding-2']),
        ('Service','', ['nt548-eso-dev-webhook']),
        ('Secret','', ['nt548-eso-dev-webhook']),
    ):
        chart += [{'group':group,'kind':kind,'namespace':'external-secrets','name':name} for name in names]
    ns = [{'group':'','kind':'Namespace','namespace':'','name':name} for name in sync.NAMESPACES]
    return {'bootstrap': {'manifests':docs,'source_sha256':'d'*64,'helper_sha256':BOOT_SHA,'source_revision':REV,'source_published':True,'unpublished_paths':[]}, 'resources':{'namespaces':ns,'eso':chart},'sync_helper_sha256':SYNC_SHA}


class FakeArgo:
    def __init__(self, payload, component='namespaces'):
        self.payload = payload
        self.calls = []
        self.apps = {}
        self.metadata = {}
        self.raise_after_patch = False
        self.allow_production = False
        self.can_calls = []
        for desired in payload['bootstrap']['manifests']:
            if desired['kind']!='Application': continue
            obj=copy.deepcopy(desired)
            obj['metadata'].update(uid='uid-'+desired['metadata']['name'],resourceVersion='22')
            selected='namespaces' if desired['metadata']['name']=='platform-namespaces' else 'eso'
            obj['status']={'sync': {'status':'OutOfSync'},'health':{'status':'Missing'},'resources':copy.deepcopy(payload['resources'][selected])}
            obj['status']['sync'].update({'revision':REV} if selected=='namespaces' else {'revisions':['2.15.0',REV,REV]})
            self.apps[obj['metadata']['name']]=obj
        if component=='eso': self.make_healthy('namespaces')

    def make_healthy(self, component):
        obj=self.apps[sync.APPS[component]]
        obj['status']['sync']['status']='Synced'; obj['status']['health']['status']='Healthy'; obj.pop('operation',None)
        for item in self.payload['resources'][component]:
            annotation=sync.APPS[component]+':'+item['group']+'/'+item['kind']+':'+item['namespace']+'/'+item['name']
            self.metadata[sync.key(item)]={'uid':'uid-'+item['name'],'annotations':{'argocd.argoproj.io/tracking-id':annotation}}

    def __call__(self,args,payload=None):
        self.calls.append((copy.deepcopy(args),copy.deepcopy(payload)))
        if args[:4]==['-n','argocd','get','Application']:
            return json.dumps(self.apps[args[4]])
        if args[:4]==['-n','argocd','patch','application']:
            if '--dry-run=server' in args: return 'dry run'
            steps=json.loads(args[args.index('-p')+1]); obj=self.apps[args[4]]
            if steps[0]['value']!=obj['metadata']['resourceVersion']: raise ValueError('Conflict')
            obj['operation']=steps[1]['value']
            if self.raise_after_patch: raise subprocess.TimeoutExpired('kubectl',45)
            return 'patched'
        if 'jsonpath-as-json={.metadata}' in args:
            pos=args.index('get'); kind_group=args[pos+1]; name=args[pos+2]
            kind,_,group=kind_group.partition('.')
            namespace=args[1] if args[0]=='-n' else ''
            value=self.metadata.get((group,kind,namespace,name))
            return json.dumps([value]) if value else ''
        if args[:2]==['get','namespace']:
            return json.dumps({'metadata':{'labels':{'environment':sync.NAMESPACES[args[2]]}},'status':{'phase':'Active'}})
        if args[:3]==['-n','external-secrets','get'] and args[3]=='deployment':
            return json.dumps({'metadata':{'generation':3},'spec':{'replicas':1},'status':{'observedGeneration':3,'updatedReplicas':1,'readyReplicas':1,'availableReplicas':1}})
        if args[:2]==['get','crd']:
            return json.dumps({'status':{'conditions':[{'type':'Established','status':'True'}]}})
        raise AssertionError(args)

    def can(self,args):
        self.can_calls.append(args)
        assert not any('--resource-name' in x for x in args)
        if 'endpointslices.discovery.k8s.io' in args: return args[0] in ('list', 'watch')
        if 'rag-production' in args: return self.allow_production
        if '--all-namespaces' in args or '--subresource=token' in args: return False
        if any('cert-controller' in x for x in args): return 'external-secrets' in args
        return 'rag-dev' in args

    def writes(self):
        return [args for args,_ in self.calls if 'patch' in args and '--dry-run=server' not in args]


class EsoSyncTests(unittest.TestCase):
    def setUp(self):
        self.guard=patch.object(boot,'operate',return_value={'cluster_state_sha256':'e'*64})
        self.guard.start(); self.addCleanup(self.guard.stop)
        self.ns_guard=patch.object(sync,'verify_namespace_bootstrap',return_value={'cluster_state_sha256':'e'*64})
        self.ns_guard.start(); self.addCleanup(self.ns_guard.stop)

    def test_namespace_bootstrap_does_not_require_issuer_or_eso_objects(self):
        self.ns_guard.stop()
        docs=fixture()['bootstrap']['manifests']
        wanted=[x for x in docs if boot.identity(x) in {'AppProject/nt548-platform-namespaces','Application/platform-namespaces'}]
        calls=[]
        def run(args,payload=None):
            calls.append(args)
            if args==['get','--raw=/readyz']: return 'ok'
            if args==['get','nodes','-o','json']:
                return json.dumps({'items':[{'metadata':{'name':name},'status':{'conditions':[{'type':'Ready','status':'True'}]}} for name in ('control-plane','worker-1','worker-2')]})
            if args[:2]==['get','crd']:
                return json.dumps({'spec':{'versions':[{'name':'v1alpha1','schema':{'openAPIV3Schema':{'properties':{'spec':{'properties':{'clusterResourceWhitelist':{'items':{'properties':{'name':{'type':'string'}}}}}}}}}}]}})
            if args[:4]==['-n','argocd','get','secret']: return 'secret/repo-nt548-github'
            if args[:3]==['-n','argocd','get']:
                return json.dumps(next(x for x in wanted if x['kind']==args[3] and x['metadata']['name']==args[4]))
            raise AssertionError(args)
        result=sync.verify_namespace_bootstrap(docs,run)
        self.assertEqual(len(result['cluster_state_sha256']),64)
        self.assertFalse(any('openid' in ' '.join(x) for x in calls))
        self.assertFalse(any('external-secrets' in ' '.join(x) for x in calls))

    def call(self,action,payload,client,component='namespaces',plan=None,wait=0):
        return sync.operate(action,component,payload,run=client,can=client.can,sync_sha=SYNC_SHA,bootstrap_sha=BOOT_SHA,
                            expected_source=(plan or {}).get('source_sha256',''),expected_state=(plan or {}).get('cluster_state_sha256',''),wait_seconds=wait)

    def test_plan_never_requests_sync_and_uses_server_dry_run(self):
        p=fixture(); c=FakeArgo(p); report=self.call('plan',p,c)
        self.assertEqual(report['status'],'WOULD_SYNC_APPLICATION'); self.assertFalse(report['changed'])
        self.assertEqual(c.writes(),[])
        self.assertTrue(any('--dry-run=server' in args for args,_ in c.calls))

    def test_apply_pins_revision_no_prune_and_only_operation_patch(self):
        p=fixture(); c=FakeArgo(p); plan=self.call('plan',p,c); report=self.call('apply',p,c,plan=plan)
        self.assertEqual(report['status'],'SYNC_REQUESTED'); self.assertEqual(len(c.writes()),1)
        operation=c.apps['platform-namespaces']['operation']; spec=operation['sync']
        self.assertEqual(spec['revision'],REV); self.assertFalse(spec['prune'])
        self.assertEqual(len(spec['resources']),4); self.assertEqual(spec['syncStrategy'],{'apply':{}})
        self.assertNotIn('automated',c.apps['platform-namespaces']['spec']['syncPolicy'])

    def test_stale_source_or_resource_owner_blocks_apply(self):
        p=fixture(); c=FakeArgo(p); plan=self.call('plan',p,c)
        plan['source_sha256']='f'*64
        with self.assertRaises(ValueError): self.call('apply',p,c,plan=plan)
        self.assertEqual(c.writes(),[])
        c.metadata[sync.key(p['resources']['namespaces'][0])]={'uid':'foreign','labels':{'app.kubernetes.io/instance':'other'}}
        with self.assertRaisesRegex(ValueError,'owner'): self.call('plan',p,c)

    def test_existing_operation_and_stale_argo_revision_are_rejected(self):
        for case in ('busy','revision','inventory'):
            p=fixture(); c=FakeArgo(p); app=c.apps['platform-namespaces']
            if case=='busy': app['operation']={'sync':{}}
            elif case=='revision': app['status']['sync']['revision']='f'*40
            else: app['status']['resources'].pop()
            with self.subTest(case=case),self.assertRaises(ValueError): self.call('plan',p,c)
            self.assertEqual(c.writes(),[])

    def test_namespace_verify_and_apply_rerun_are_readonly(self):
        p=fixture(); c=FakeArgo(p); c.make_healthy('namespaces')
        self.assertEqual(self.call('verify',p,c)['active_namespaces'],4)
        self.assertEqual(self.call('apply',p,c)['status'],'SYNC_RUNTIME_VERIFIED')
        self.assertEqual(c.writes(),[])

    def test_uncertain_write_does_not_retry(self):
        p=fixture(); c=FakeArgo(p); plan=self.call('plan',p,c); c.raise_after_patch=True
        result=self.call('apply',p,c,plan=plan)
        self.assertEqual(result['status'],'SYNC_REQUEST_UNCERTAIN'); self.assertTrue(result['changed'])
        self.assertEqual(len(c.writes()),1)

    def test_chart_requires_healthy_namespaces_and_uses_three_revisions(self):
        p=fixture(); c=FakeArgo(p,'eso'); c.apps['platform-namespaces']['status']['sync']['status']='OutOfSync'
        with self.assertRaisesRegex(ValueError,'namespaces'): self.call('plan',p,c,'eso')
        c.make_healthy('namespaces'); plan=self.call('plan',p,c,'eso')
        self.call('apply',p,c,'eso',plan=plan)
        op=c.apps['platform-external-secrets']['operation']['sync']
        self.assertEqual(op['revisions'],['2.15.0',REV,REV]); self.assertEqual(len(op['resources']),38)

    def test_chart_verify_checks_ready_crds_and_impersonation_rbac(self):
        p=fixture(); c=FakeArgo(p,'eso'); c.make_healthy('eso')
        result=self.call('verify',p,c,'eso')
        self.assertEqual(result['ready_deployments'],3); self.assertEqual(result['established_crds'],20)
        self.assertEqual(result['rbac_impersonation_checks'],10); self.assertFalse(result['sts_verified'])
        self.assertEqual(c.writes(),[])
        c.allow_production=True
        with self.assertRaisesRegex(ValueError,'RBAC'): self.call('verify',p,c,'eso')

    def test_rbac_repair_syncs_only_owned_cert_role(self):
        p=fixture(); c=FakeArgo(p,'eso')
        target=next(x for x in p['resources']['eso'] if sync.key(x)==sync.CERT_ROLE)
        c.metadata[sync.key(target)]={'uid':'cert-role-uid','resourceVersion':'17','annotations':{'argocd.argoproj.io/tracking-id':'platform-external-secrets:rbac.authorization.k8s.io/ClusterRole:external-secrets/nt548-eso-dev-cert-metadata'}}
        plan=self.call('plan',p,c,'eso-rbac')
        self.assertEqual(plan['resource_count'],1); self.assertEqual(c.writes(),[])
        self.call('apply',p,c,'eso-rbac',plan=plan)
        spec=c.apps['platform-external-secrets']['operation']['sync']
        self.assertEqual(spec['resources'],[target]); self.assertFalse(spec['prune'])
        self.assertEqual(spec['revisions'],['2.15.0',REV,REV])

    def test_rbac_repair_rejects_missing_or_foreign_tracking(self):
        for metadata in (None, {'uid':'x','labels':{'app.kubernetes.io/instance':'platform-external-secrets'}}, {'uid':'x','annotations':{'argocd.argoproj.io/tracking-id':'other:rbac.authorization.k8s.io/ClusterRole:external-secrets/nt548-eso-dev-cert-metadata'}}):
            p=fixture(); c=FakeArgo(p,'eso')
            if metadata is not None: c.metadata[sync.CERT_ROLE]=metadata
            with self.subTest(metadata=metadata),self.assertRaises(ValueError): self.call('plan',p,c,'eso-rbac')
            self.assertEqual(c.writes(),[])

    def test_rbac_repair_rejects_changed_uid_after_plan(self):
        p=fixture(); c=FakeArgo(p,'eso')
        c.metadata[sync.CERT_ROLE]={'uid':'old','resourceVersion':'17','annotations':{'argocd.argoproj.io/tracking-id':'platform-external-secrets:rbac.authorization.k8s.io/ClusterRole:external-secrets/nt548-eso-dev-cert-metadata'}}
        plan=self.call('plan',p,c,'eso-rbac')
        c.metadata[sync.CERT_ROLE]['uid']='new'
        with self.assertRaisesRegex(ValueError,'Source/state'): self.call('apply',p,c,'eso-rbac',plan=plan)
        self.assertEqual(c.writes(),[])

    def test_rbac_repair_rejects_changed_resource_version(self):
        p=fixture(); c=FakeArgo(p,'eso')
        c.metadata[sync.CERT_ROLE]={'uid':'same','resourceVersion':'17','annotations':{'argocd.argoproj.io/tracking-id':'platform-external-secrets:rbac.authorization.k8s.io/ClusterRole:external-secrets/nt548-eso-dev-cert-metadata'}}
        plan=self.call('plan',p,c,'eso-rbac')
        c.metadata[sync.CERT_ROLE]['resourceVersion']='18'
        with self.assertRaisesRegex(ValueError,'Source/state'): self.call('apply',p,c,'eso-rbac',plan=plan)
        self.assertEqual(c.writes(),[])

    def test_provider_secret_or_binding_component_is_never_synced(self):
        p=fixture(); c=FakeArgo(p,'eso')
        with self.assertRaises(ValueError): self.call('plan',p,c,'binding')
        p['resources']['eso'][-1]['name']='rag-provider-credentials'
        with self.assertRaises(ValueError): self.call('plan',p,c,'eso')
        self.assertEqual(c.writes(),[])

    def test_verify_timeout_or_failed_operation_never_sends_sync(self):
        for phase in ('Running','Failed'):
            p=fixture(); c=FakeArgo(p); c.apps['platform-namespaces']['status']['operationState']={'phase':phase}
            with self.subTest(phase=phase),self.assertRaises(ValueError): self.call('verify',p,c)
            self.assertEqual(c.writes(),[])

    def test_unpublished_source_or_helper_drift_rejected(self):
        for case in ('publish','helper','auto'):
            p=fixture(); c=FakeArgo(p)
            if case=='publish': p['bootstrap']['source_published']=False; p['bootstrap']['unpublished_paths']=['missing']
            elif case=='helper': p['sync_helper_sha256']='f'*64
            else: c.apps['platform-namespaces']['spec']['syncPolicy']['automated']={}
            with self.subTest(case=case),self.assertRaises(ValueError): self.call('plan',p,c)
            self.assertEqual(c.writes(),[])

    def test_secret_projection_and_resource_identity_exclude_data(self):
        obj={'apiVersion':'v1','kind':'Secret','metadata':{'name':'nt548-eso-dev-webhook','namespace':'external-secrets'},'data':{'private':'not-a-real-key'}}
        item=sync.resource(obj)
        self.assertNotIn('data',item)
        calls=[]
        def read(args,payload=None):
            calls.append(args)
            return json.dumps([{'uid':'fixture'}])
        self.assertEqual(sync.metadata(read,item),{'uid':'fixture'})
        self.assertIn('jsonpath-as-json={.metadata}',calls[0])
        self.assertNotIn('not-a-real-key',json.dumps(item))

    def test_inline_ansible_loader_compiles_unicode_and_preserves_hashes(self):
        import hashlib
        import jinja2
        play=yaml.safe_load((ROOT/'infrastructure/kubernetes/ansible/playbooks/76-sync-eso-platform.yml').read_text())[1]
        task=next(x for x in play['tasks'] if x.get('ansible.builtin.command',{}).get('argv',[])[0:2]==['/usr/bin/python3','-c'])
        wrapper=task['ansible.builtin.command']['argv'][2]
        env=jinja2.Environment(); env.filters['to_json']=json.dumps
        bootstrap_source='value="Tiếng Việt có dấu và dấu nháy"\r\n'
        sync_source='import manage_eso_bootstrap as loaded\r\nloaded.result = {"value": loaded.value, "bootstrap": _bootstrap_source_sha, "sync": _sync_source_sha}\r\n'
        rendered=env.from_string(wrapper).render(eso_bootstrap_source=bootstrap_source,eso_sync_source=sync_source)
        # Chạy loader thật với hai module fixture, không có main/kết nối cluster.
        with patch.dict(sys.modules):
            exec(compile(rendered,'<ansible-inline-loader>','exec'),{})
            result=sys.modules['manage_eso_bootstrap'].result
        self.assertEqual(result,{'value':'Tiếng Việt có dấu và dấu nháy','bootstrap':hashlib.sha256(bootstrap_source.replace('\r\n','\n').encode()).hexdigest(),'sync':hashlib.sha256(sync_source.replace('\r\n','\n').encode()).hexdigest()})


if __name__=='__main__':
    unittest.main()
